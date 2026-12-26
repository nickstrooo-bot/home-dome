"""Home Dome self-check — the guardian proves itself, out loud.

    python3 selfcheck.py

Run it at the end of setup, or any time the household wants the
guardian to show its working. It asks six questions of the live
guardian and its records:

  1. Does the guardian answer? (The watchdog's own probe: the
     guardian is asked its own name, which it answers itself.)
  2. Does blocking work? A tracker name everyone recognises is
     asked for, live, and must come back with the dead-end answer.
  3. Do good names get real answers? An ordinary name is asked
     for, live, and must come back with a real answer — proof the
     road through the upstream is open.
  4. How many devices has the guardian seen, and what is the
     loudest stop it has made — a broker worth naming?
  5. Does the diary expire? Retention is read from the same
     config the guardian itself honours: detail must be set to
     fold away after a positive number of days.
  6. Is the watchdog awake, and is the weekly report scheduled?

The answers are printed first as ONE short spoken paragraph, in
the weekly report's voice — the paragraph is the product — and
then as one PASS or FAIL line per check, for whoever wants the
detail. Exit code 0 means every check passed.

The check talks to the guardian on this machine and reads files
on this machine. The two live questions go to the guardian, never
past it — the allowed one is forwarded by the guardian to the
upstream the household chose, exactly as any device's question
would be. Nothing else leaves the house; there is nothing here
that could send it.
"""

import argparse
import json
import os
import socket
import sqlite3
import struct
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

# The two live questions. The tracker name is on every household's
# lists (it is the name the self-test has always used); the good
# name is the IETF's reserved example, answered by the upstream
# like any ordinary name. Both are overridable in config.json
# under "selfcheck", for households whose lists differ.
TRACKER_DOMAIN = "google-analytics.com"
GOOD_DOMAIN = "www.example.com"


def _encode_name(domain):
    return b"".join(bytes([len(p)]) + p.encode()
                    for p in domain.split(".")) + b"\x00"


def dns_query_tcp(host, port, domain, qtype=1, timeout=5.0):
    """One live question to the guardian, over TCP.

    TCP because the guardian speaks it through the same decision
    path as UDP (RFC 7766), and because some sandboxes and some
    networks treat loopback UDP poorly. Returns the raw response,
    or None if nothing answered.
    """
    packet = struct.pack(">HHHHHH", 0x5150, 0x0100, 1, 0, 0, 0) \
        + _encode_name(domain) + struct.pack(">HH", qtype, 1)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect((host, port))
        sock.sendall(struct.pack(">H", len(packet)) + packet)
        header = sock.recv(2)
        if len(header) < 2:
            return None
        (size,) = struct.unpack(">H", header)
        data = b""
        while len(data) < size:
            chunk = sock.recv(size - len(data))
            if not chunk:
                break
            data += chunk
        return data or None
    except OSError:
        return None
    finally:
        sock.close()


def _rcode(response):
    return struct.unpack(">H", response[2:4])[0] & 0x000F


def _ancount(response):
    return struct.unpack(">H", response[6:8])[0]


def _answer_a(response):
    if response is None or _ancount(response) == 0:
        return None
    return socket.inet_ntoa(response[-4:])


def _number_word(n):
    return f"{n:,}"


def run_checks(base_dir):
    """Run the five checks. Returns (summary, results, facts).

    results: [(name, ok, detail)] in spoken order.
    facts: the numbers the summary paragraph is built from, so the
    self-test can check the paragraph against the same facts.
    """
    with open(os.path.join(base_dir, "config.json"),
              encoding="utf-8") as fh:
        config = json.load(fh)
    rcfg = config.get("resolver", {})
    port = int(rcfg.get("port", 53))
    probe_domain = config.get("watchdog", {}).get("probe_domain",
                                                  "home.dome")
    block_response = rcfg.get("block_response", "zero")
    scfg = config.get("selfcheck", {})
    tracker = scfg.get("tracker_domain", TRACKER_DOMAIN)
    good = scfg.get("good_domain", GOOD_DOMAIN)
    data_dir = os.path.join(
        base_dir, config.get("paths", {}).get("data_dir", "data"))
    db_path = os.path.join(data_dir, "home_dome.db")
    results = []
    facts = {}

    # 1. The guardian answers.
    import watchdog as watchdog_mod
    answers = watchdog_mod.probe("127.0.0.1", port, probe_domain)
    results.append(("the guardian answers", answers,
                    "" if answers else
                    "no answer to its own name on 127.0.0.1:"
                    f"{port} — is the guardian running?"))
    facts["answers"] = answers

    # 2. Blocking works, live.
    resp = dns_query_tcp("127.0.0.1", port, tracker)
    if block_response == "nxdomain":
        blocked_ok = resp is not None and _rcode(resp) == 3
    else:
        blocked_ok = _answer_a(resp) == "0.0.0.0"
    results.append(("blocking works", blocked_ok,
                    "" if blocked_ok else
                    f"{tracker} did not come back with the "
                    "dead-end answer"))
    facts["tracker"] = tracker

    # 3. Good names get real answers, live.
    resp = dns_query_tcp("127.0.0.1", port, good)
    good_ok = (resp is not None and _rcode(resp) == 0
               and _ancount(resp) >= 1
               and _answer_a(resp) not in (None, "0.0.0.0"))
    results.append(("good names get real answers", good_ok,
                    "" if good_ok else
                    f"{good} did not come back with a real answer "
                    "— the upstream may be unreachable"))
    facts["good"] = good

    # 4. Devices seen, and the loudest stop worth naming.
    devices = 0
    top = None
    total_blocked = 0
    db_ok = os.path.exists(db_path)
    if db_ok:
        try:
            conn = sqlite3.connect(db_path, timeout=5)
            conn.row_factory = sqlite3.Row
            # The guardian machine's own probes arrive from
            # loopback and are registered like any arrival; they
            # are the guardian itself, not a household device, so
            # the spoken count leaves them out.
            devices = conn.execute(
                "SELECT COUNT(*) c FROM devices WHERE ip NOT IN "
                "('127.0.0.1', '::1')").fetchone()["c"]
            total_blocked = conn.execute(
                "SELECT COUNT(*) c FROM queries WHERE action = "
                "'blocked'").fetchone()["c"]
            row = conn.execute(
                "SELECT domain, category, device_ip, COUNT(*) c "
                "FROM queries WHERE action = 'blocked' AND "
                "category = 'data-brokers' GROUP BY domain, "
                "device_ip ORDER BY c DESC LIMIT 1").fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT domain, category, device_ip, "
                    "COUNT(*) c FROM queries WHERE action = "
                    "'blocked' GROUP BY domain, device_ip "
                    "ORDER BY c DESC LIMIT 1").fetchone()
            if row is not None:
                dev = conn.execute(
                    "SELECT name FROM devices WHERE ip = ?",
                    (row["device_ip"],)).fetchone()
                top = {"domain": row["domain"],
                       "category": row["category"],
                       "count": row["c"],
                       "device": dev["name"] if dev
                       else "the device at " + row["device_ip"]}
            conn.close()
        except sqlite3.Error:
            db_ok = False
    results.append(("the guardian has been watching", db_ok,
                    "" if db_ok else
                    "the household log cannot be read"))
    facts["devices"] = devices
    facts["total_blocked"] = total_blocked
    facts["top"] = top

    # 5. The diary expires: retention reads the same number the
    # guardian itself reads at startup (config retention
    # .detail_days, 56 when unset) and prunes by. Anything that
    # is not a positive number of days means the diary would be
    # kept forever, which the owner's law does not allow.
    raw_days = config.get("retention", {}).get("detail_days", 56)
    try:
        detail_days = float(raw_days)
    except (TypeError, ValueError):
        detail_days = None
    retention_on = detail_days is not None and detail_days > 0
    results.append(("the diary expires", retention_on,
                    "" if retention_on else
                    f"retention.detail_days is {raw_days!r} — set "
                    "a positive number of days in config.json "
                    "(56 is the standard) or the household log "
                    "never expires"))
    facts["retention_on"] = retention_on
    facts["detail_days"] = detail_days

    # 6a. The watchdog is awake: its own heartbeat file, fresh —
    # or, on a systemd machine, the unit itself says active.
    interval = float(config.get("watchdog", {}).get(
        "probe_interval_seconds", 30))
    beat_path = os.path.join(data_dir, "watchdog-heartbeat.json")
    dog_awake = False
    try:
        with open(beat_path, encoding="utf-8") as fh:
            beat = json.load(fh)
        dog_awake = time.time() - float(beat["ts"]) <= max(
            3 * interval, 90)
    except (OSError, ValueError, KeyError):
        dog_awake = False
    if not dog_awake:
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", "home-dome-watchdog"],
                capture_output=True, text=True, timeout=5)
            dog_awake = proc.stdout.strip() == "active"
        except (OSError, subprocess.SubprocessError):
            dog_awake = False
    results.append(("the watchdog is awake", dog_awake,
                    "" if dog_awake else
                    "no fresh watchdog heartbeat — is the watchdog "
                    "running?"))
    facts["watchdog"] = dog_awake

    # 6b. The weekly report is scheduled: an activated timer, the
    # generated timer from install, or a cron line.
    schedule = False
    try:
        proc = subprocess.run(
            ["systemctl", "is-enabled", "home-dome-report.timer"],
            capture_output=True, text=True, timeout=5)
        schedule = proc.stdout.strip() == "enabled"
    except (OSError, subprocess.SubprocessError):
        schedule = False
    if not schedule:
        schedule = os.path.exists(os.path.join(
            base_dir, "deploy", "generated",
            "home-dome-report.timer"))
    if not schedule:
        try:
            proc = subprocess.run(["crontab", "-l"],
                                  capture_output=True, text=True,
                                  timeout=5)
            schedule = "report.py" in proc.stdout
        except (OSError, subprocess.SubprocessError):
            schedule = False
    results.append(("the weekly report is scheduled", schedule,
                    "" if schedule else
                    "no report timer or cron line found — run "
                    "install.py --systemd, or add the cron line "
                    "from DEPLOY.md"))
    facts["schedule"] = schedule

    # The spoken paragraph, in the report's voice, from the facts.
    import report as report_mod
    with open(os.path.join(base_dir, "descriptions.json"),
              encoding="utf-8") as fh:
        descriptions = json.load(fh)
    descriptions.pop("_comment", None)
    sentences = []
    if facts["answers"]:
        sentences.append("I am live.")
    else:
        sentences.append("I am not answering, and that is the "
                         "first thing to fix.")
        sentences.append("If I should be running, DEPLOY.md "
                         "shows how to start me.")
    if devices == 1:
        sentences.append("I can see 1 device.")
    else:
        sentences.append(f"I can see {_number_word(devices)} "
                         "devices.")
    if top is not None:
        who = report_mod.describe(top["domain"], descriptions,
                                  top["category"])
        times = ("once" if top["count"] == 1
                 else f"{_number_word(top['count'])} times")
        if total_blocked and total_blocked != top["count"]:
            sentences.append(
                f"In the time I have been watching, I have already "
                f"stopped {top['device']} calling {who} {times} — "
                f"and {_number_word(total_blocked)} stopped calls "
                f"in all.")
        else:
            sentences.append(
                f"In the time I have been watching, I have already "
                f"stopped {top['device']} calling {who} {times}.")
    elif facts["answers"]:
        sentences.append("Nothing has needed stopping yet.")
    if dog_awake and schedule:
        sentences.append("My watchdog is awake, and your weekly "
                         "report is scheduled.")
    elif dog_awake:
        sentences.append("My watchdog is awake, but your weekly "
                         "report is not scheduled yet.")
    elif schedule:
        sentences.append("Your weekly report is scheduled, but my "
                         "watchdog has not been seen awake.")
    else:
        sentences.append("My watchdog has not been seen awake, "
                         "and your weekly report is not scheduled "
                         "yet.")
    if not retention_on:
        sentences.append("And my diary is set to never expire — "
                         "that needs fixing in config.json.")
    summary = " ".join(sentences)
    return summary, results, facts


def main():
    parser = argparse.ArgumentParser(
        description="Home Dome self-check: the guardian proves "
                    "itself, out loud")
    parser.add_argument("--base", default=BASE,
                        help="the Home Dome folder (default: this "
                             "file's folder)")
    args = parser.parse_args()
    summary, results, _facts = run_checks(args.base)
    print(summary)
    print()
    for name, ok, detail in results:
        line = f"  [{'PASS' if ok else 'FAIL'}] {name}"
        if detail and not ok:
            line += f" — {detail}"
        print(line)
    failed = [r for r in results if not r[1]]
    print()
    print("All checks passed." if not failed else
          f"{len(failed)} of {len(results)} checks failed — the "
          "FAIL lines above say what to look at, and DEPLOY.md "
          "says how.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
