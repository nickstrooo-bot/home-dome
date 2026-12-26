"""Home Dome self-test.

Simulates a week in the (fictional) Hartley household and checks the
guardian does what the README promises:

  * the installer runs on three answers and writes a sane config;
  * blocked names get dead-end answers, allowed names get real ones;
  * a child's device is shielded from things an adult's is not;
  * a brand-new device raises exactly one alert;
  * the watchdog catches the guardian dying, says so loudly, uses
    its restart hook, and reports the recovery;
  * the weekly report comes out in plain language with the lines
    the household is promised — including the data broker the TV
    tried to call 212 times;
  * and throughout all of it, not one connection is attempted to
    anywhere except loopback (the fake upstream and the guardian
    itself). A socket guard watches every send in this process and
    the test fails if anything reaches for the real internet.

Run:  python3 selftest.py        (exit code 0 = all checks passed)
"""

import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fixture_week
from fixture_week import FakeUpstream, make_packet

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
          + (f" — {detail}" if detail and not ok else ""))


# ------------------------------------------------------------ socket guard

_real_socket = socket.socket
_violations = []


class GuardedSocket(_real_socket):
    def _watch(self, address):
        if isinstance(address, tuple) and address:
            host = address[0]
            if host not in ("127.0.0.1", "::1", "localhost"):
                _violations.append(address)

    def sendto(self, data, *args):
        if args and isinstance(args[-1], tuple):
            self._watch(args[-1])
        elif len(args) > 1 and isinstance(args[1], tuple):
            self._watch(args[1])
        return super().sendto(data, *args)

    def connect(self, address):
        self._watch(address)
        return super().connect(address)

    def connect_ex(self, address):
        self._watch(address)
        return super().connect_ex(address)


def free_udp_port():
    sock = _real_socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def dns_query(port, domain, qtype=1):
    """One live question to the guardian, over TCP.

    (TCP because this machine's sandbox forbids loopback UDP — see
    the README's testing note. The guardian speaks both, through the
    same decision path, and the rest of this suite drives that path
    directly as well.)
    """
    packet = make_packet(domain, qtype, txid=0x2222)
    sock = _real_socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)
    sock.connect(("127.0.0.1", port))
    sock.sendall(struct.pack(">H", len(packet)) + packet)
    header = sock.recv(2)
    (size,) = struct.unpack(">H", header)
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            break
        data += chunk
    sock.close()
    return data


def answer_ip(response):
    """The last 4 bytes of a one-answer A response."""
    ancount = struct.unpack(">H", response[6:8])[0]
    if ancount == 0:
        return None
    return socket.inet_ntoa(response[-4:])


def copy_tree(dst):
    src = os.path.dirname(os.path.abspath(__file__))
    for name in os.listdir(src):
        if name in ("data", "__pycache__") or name == "selftest.py":
            continue
        path = os.path.join(src, name)
        if os.path.isdir(path):
            shutil.copytree(path, os.path.join(dst, name))
        else:
            shutil.copyfile(path, os.path.join(dst, name))


def write_config(base, upstream, guardian_port, data_dir="data"):
    config = {
        "household": {"name": "the Hartley family"},
        "profile": {"name": "family"},
        "resolver": {"bind": "127.0.0.1", "port": guardian_port,
                     "upstream_dns": "127.0.0.1",
                     "upstream_port": upstream.port,
                     "upstream_transport": "tcp",
                     "upstream_tcp_port": upstream.tcp_port,
                     "block_response": "zero"},
        "alerts": {"file": True, "webhook_url": "",
                   "dedupe_window_seconds": 3600},
        "watchdog": {"probe_domain": "home.dome",
                     "heartbeat_seconds": 2,
                     "probe_interval_seconds": 1},
        "paths": {"data_dir": data_dir},
        "devices": {"known": [
            {"ip": fixture_week.TV, "name": "Living room TV", "kid": False},
            {"ip": fixture_week.TABLET, "name": "Wren's tablet", "kid": True},
            {"ip": fixture_week.PHONE, "name": "Alex's phone", "kid": False},
            {"ip": fixture_week.LAPTOP, "name": "Jordan's laptop", "kid": False},
            {"ip": fixture_week.DOORBELL, "name": "Front doorbell", "kid": False},
        ]},
    }
    with open(os.path.join(base, "config.json"), "w",
              encoding="utf-8") as fh:
        json.dump(config, fh)
    return config


def main():
    tmp = tempfile.mkdtemp(prefix="home-dome-test-")
    base = os.path.join(tmp, "tree")
    os.makedirs(base)
    copy_tree(base)
    sys.path.insert(0, base)
    print(f"Home Dome self-test (sandbox: {base})")

    # ---------------------------------------------------------- installer
    proc = subprocess.run(
        [sys.executable, os.path.join(base, "install.py")],
        input="the Hartley family\n\nfamily\n",
        capture_output=True, text=True, timeout=60)
    with open(os.path.join(base, "config.json"), encoding="utf-8") as fh:
        installed = json.load(fh)
    check("installer runs on three answers", proc.returncode == 0,
          proc.stderr[-300:])
    check("installer wrote the household name",
          installed["household"]["name"] == "the Hartley family")
    check("installer kept alerts file-only by default",
          installed["alerts"]["webhook_url"] == "")
    check("installer created the data directory marker",
          os.path.exists(os.path.join(base, "data", "INSTALLED")))

    # uninstall, in a second copy so the first stays usable
    base2 = os.path.join(tmp, "tree2")
    os.makedirs(base2)
    copy_tree(base2)
    subprocess.run([sys.executable, os.path.join(base2, "install.py")],
                   input="x\n\nfamily\n", capture_output=True, text=True,
                   timeout=60)
    proc = subprocess.run(
        [sys.executable, os.path.join(base2, "install.py"),
         "--uninstall"],
        input="yes\n", capture_output=True, text=True, timeout=60)
    check("uninstall removes the generated data on a typed yes",
          proc.returncode == 0
          and not os.path.exists(os.path.join(base2, "data")))

    # ------------------------------------------------------ live guardian
    upstream = FakeUpstream().start()
    guardian_port = free_udp_port()
    config = write_config(base, upstream, guardian_port)
    data_dir = os.path.join(base, "data")

    socket.socket = GuardedSocket
    try:
        import guardian as guardian_mod
        import watchdog as watchdog_mod
        import report as report_mod

        guardian = guardian_mod.Guardian(config, base)
        guardian.start()
        time.sleep(0.3)
        try:
            resp = dns_query(guardian_port, "google-analytics.com")
            check("tracker blocked with a dead-end answer",
                  answer_ip(resp) == "0.0.0.0")
            resp = dns_query(guardian_port, "www.bbc.co.uk")
            check("allowed name reaches the upstream answer",
                  answer_ip(resp) == "192.0.2.55")
            resp = dns_query(guardian_port, "metrics.viddata-broker.com")
            check("data broker blocked", answer_ip(resp) == "0.0.0.0")
            resp = dns_query(guardian_port, "pornhub.com")
            check("adult site blocked under the family profile",
                  answer_ip(resp) == "0.0.0.0")

            # per-device: social blocked for the child, allowed for the adult
            resp = guardian.handle_query(
                make_packet("www.tiktok.com"), fixture_week.TABLET)
            check("social site blocked on the child's tablet",
                  answer_ip(resp) == "0.0.0.0")
            resp = guardian.handle_query(
                make_packet("www.tiktok.com"), fixture_week.PHONE)
            check("the same social site is allowed on an adult's phone",
                  answer_ip(resp) == "192.0.2.55")

            # new device: one alert, however often it asks
            for _ in range(4):
                guardian.handle_query(
                    make_packet("www.google.com"), fixture_week.STRANGER)
            with open(os.path.join(data_dir, "alerts.jsonl"),
                      encoding="utf-8") as fh:
                alerts = [json.loads(line) for line in fh]
            new_dev = [a for a in alerts if a["kind"] == "new-device"
                       and a["subject"] == fixture_week.STRANGER]
            check("new device raised exactly one alert", len(new_dev) == 1,
                  f"saw {len(new_dev)}")
            check("no new-device alert for a named device",
                  not any(a["kind"] == "new-device"
                          and a["subject"] == fixture_week.TV
                          for a in alerts))

            # ------------------------------------------------ watchdog
            restarts = []
            dog = watchdog_mod.Watchdog(
                config, base,
                restart=lambda: restarts.append(1) or guardian.start())
            check("watchdog sees a healthy guardian",
                  dog.check_once() == "up")
            guardian.stop()
            heartbeat = os.path.join(data_dir, "heartbeat.json")
            if os.path.exists(heartbeat):
                os.remove(heartbeat)
            first = dog.check_once()
            second = dog.check_once()
            check("watchdog calls one failure a suspicion",
                  first == "suspect")
            check("watchdog calls two failures a fact", second == "down")
            check("watchdog used its restart hook", len(restarts) == 1)
            with open(os.path.join(data_dir, "alerts.jsonl"),
                      encoding="utf-8") as fh:
                alerts = [json.loads(line) for line in fh]
            check("the death was alerted, not silent",
                  any(a["kind"] == "watchdog-down" for a in alerts))
            check("the death was written into the report's data",
                  os.path.exists(dog.events_path))
            time.sleep(0.3)
            check("watchdog reports the recovery",
                  dog.check_once() == "up")
        finally:
            guardian.stop()

        # ------------------------------------------------- fixture week
        fbase = os.path.join(tmp, "fixture-tree")
        os.makedirs(fbase)
        copy_tree(fbase)
        fconfig = write_config(fbase, upstream, free_udp_port(),
                               data_dir="fixture-data")
        fguardian = guardian_mod.Guardian(fconfig, fbase)
        # Monday 14 December 2026, 8 a.m. local. Day 2 is a Wednesday.
        import datetime
        week_start = datetime.datetime(2026, 12, 14, 8, 0).timestamp()
        fixture_week.run_week(fguardian, week_start)
        fdb = os.path.join(fbase, "fixture-data", "home_dome.db")
        conn = sqlite3.connect(fdb)
        broker = conn.execute(
            "SELECT COUNT(*) FROM queries WHERE action = 'blocked'"
            " AND domain = 'metrics.viddata-broker.com'").fetchone()[0]
        total = conn.execute("SELECT COUNT(*) FROM queries").fetchone()[0]
        blocked_total = conn.execute(
            "SELECT COUNT(*) FROM queries WHERE action = 'blocked'"
        ).fetchone()[0]
        phish = conn.execute(
            "SELECT COUNT(*) FROM queries WHERE action = 'blocked'"
            " AND category = 'malware'").fetchone()[0]
        conn.close()
        planned = sum(row[3] for row in fixture_week.week_plan())
        check("the fixture week ran in full", total == planned,
              f"{total} != {planned}")
        check("the TV's data broker was stopped 212 times", broker == 212,
              f"saw {broker}")
        check("the phishing call was stopped", phish == 1)

        with open(os.path.join(fbase, "descriptions.json"),
                  encoding="utf-8") as fh:
            descriptions = json.load(fh)
        descriptions.pop("_comment", None)
        text = report_mod.generate_report(
            fdb, os.path.join(fbase, "fixture-data"),
            "the Hartley family", descriptions,
            end_ts=week_start + 7 * 86400)
        check("report names the household",
              "the Hartley family" in text)
        check("report carries the 212-call broker line",
              "tried to call a data broker 212 times" in text)
        check("report speaks about the child's tablet",
              "Wren's tablet" in text)
        check("report names the Wednesday arrival",
              "joined on Wednesday" in text)
        check("report totals match the log",
              f"asked {total:,} questions" in text
              and f"stopped {blocked_total:,} of them" in text)
        check("report verdict is honest about the phishing call",
              "Verdict: worth a look." in text)
    finally:
        socket.socket = _real_socket
        upstream.stop()

    # ----------------------------------------------------- no phone-home
    check("no connection attempted anywhere but loopback",
          not _violations, f"violations: {_violations[:3]}")
    src = os.path.dirname(os.path.abspath(__file__))
    offenders = []
    for name in ("guardian.py", "watchdog.py", "report.py",
                 "fixture_week.py", "install.py"):
        with open(os.path.join(src, name), encoding="utf-8") as fh:
            if "urllib" in fh.read():
                offenders.append(name)
    check("only the alert module touches the web stack",
          not offenders, f"urllib found in {offenders}")

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed.")
    if failed:
        print("FAILED:", ", ".join(r[0] for r in failed))
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
