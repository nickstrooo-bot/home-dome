"""Home Dome weekly report — the product's signature.

Once a week the guardian explains itself, in plain language, in a
report written to be read aloud: short sentences, no tables, numbers
inside sentences. It answers the only questions a household actually
asks:

  * How much asking happened, and how much of it we stopped.
  * Who was loudest — which device, calling what kind of company.
  * What happened on the children's devices.
  * Did anything new arrive in the house.
  * Was the guardian itself awake all week. (A dead week is named as
    a dead week. It is never dressed up as a quiet week.)

The report is generated from the database on this machine and written
to a file on this machine. It is not sent anywhere by this code; if
the household wants it in their inbox, the alert webhook or a mail
rule they configure themselves can carry it. Household logs never
leave the home — that includes this report.
"""

import argparse
import json
import os
import sqlite3
import time

CATEGORY_WORDS = {
    "malware": ("a malware or phishing address", "malware or phishing addresses"),
    "ads": ("an advertising network", "advertising networks"),
    "trackers": ("a tracker", "trackers"),
    "ads-trackers": ("an ad or tracking network", "ad and tracking networks"),
    "data-brokers": ("a data broker", "data brokers"),
    "adult": ("an adult site", "adult sites"),
    "social": ("a social site", "social sites"),
    "gambling": ("a gambling site", "gambling sites"),
}


def upstream_note_from_config(config):
    """One plain sentence naming who answers the allowed questions.

    The audit's rule: the household should know its names have a
    recipient. The report names the upstream once, and says whether
    the road to it is encrypted.
    """
    rcfg = config.get("resolver", {})
    label = rcfg.get("upstream_label") or rcfg.get("upstream_dns", "")
    transport = rcfg.get("upstream_transport", "udp")
    if rcfg.get("upstream_dns", "") in ("127.0.0.1", "::1"):
        return ("Questions we allowed through were answered by a "
                "resolver running on a machine in this house, so "
                "the names never left home at all.")
    if transport == "dot":
        return (f"Questions we allowed through were answered by "
                f"{label}, over an encrypted connection, so nobody "
                f"between this house and {label} could read the "
                f"names on the way. {label} itself sees the names "
                f"it answers — that is how DNS works, and it is the "
                f"choice recorded at install.")
    return (f"Questions we allowed through were answered by {label}, "
            f"in the clear, the way old-fashioned DNS works — "
            f"anyone on the road between this house and {label} "
            f"could read the names on the way. That is the choice "
            f"recorded at install; the installer can change it to "
            f"an encrypted service.")


def _trend_phrase(now_count, before_count):
    """'rose from X to Y' / 'fell from X to Y' / 'much the same'."""
    if before_count == 0:
        return f"began this week, at {fmt(now_count)}"
    if now_count == before_count:
        return f"the same as last week's {fmt(before_count)}"
    if abs(now_count - before_count) <= max(2, before_count // 20):
        return f"much the same as last week's {fmt(before_count)}"
    if now_count > before_count:
        return f"rose from {fmt(before_count)} last week"
    return f"fell from {fmt(before_count)} last week"


def call_phrase(count, category):
    """'1 call to a tracker' / '42 calls to trackers' — said properly."""
    singular, plural = CATEGORY_WORDS.get(
        category, (category, category))
    if count == 1:
        return f"1 call to {singular}"
    return f"{fmt(count)} calls to {plural}"


def describe(domain, descriptions, category):
    parts = domain.split(".")
    for i in range(len(parts)):
        suffix = ".".join(parts[i:])
        if suffix in descriptions:
            return descriptions[suffix]
    if category in CATEGORY_WORDS:
        return CATEGORY_WORDS[category][0]
    return "a blocked address"


def fmt(n):
    return f"{n:,}"


def day_name(ts):
    return time.strftime("%A", time.localtime(ts))


def generate_report(db_path, data_dir, household_name, descriptions,
                    end_ts=None, days=7, upstream_note=None):
    end_ts = end_ts or time.time()
    start_ts = end_ts - days * 86400
    prev_start = start_ts - days * 86400
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    total = conn.execute(
        "SELECT COUNT(*) c FROM queries WHERE ts >= ? AND ts < ?",
        (start_ts, end_ts)).fetchone()["c"]
    blocked = conn.execute(
        "SELECT COUNT(*) c FROM queries WHERE action = 'blocked'"
        " AND ts >= ? AND ts < ?", (start_ts, end_ts)).fetchone()["c"]
    by_category = conn.execute(
        "SELECT category, COUNT(*) c FROM queries WHERE action = 'blocked'"
        " AND ts >= ? AND ts < ? GROUP BY category ORDER BY c DESC",
        (start_ts, end_ts)).fetchall()
    top_blocked = conn.execute(
        "SELECT domain, category, device_ip, COUNT(*) c FROM queries"
        " WHERE action = 'blocked' AND ts >= ? AND ts < ?"
        " GROUP BY domain, device_ip ORDER BY c DESC LIMIT 3",
        (start_ts, end_ts)).fetchall()
    devices = {row["ip"]: row for row in conn.execute(
        "SELECT ip, name, kid, named, first_seen FROM devices")}
    per_device = conn.execute(
        "SELECT device_ip, COUNT(*) total,"
        " SUM(CASE WHEN action = 'blocked' THEN 1 ELSE 0 END) blocked"
        " FROM queries WHERE ts >= ? AND ts < ?"
        " GROUP BY device_ip ORDER BY total DESC",
        (start_ts, end_ts)).fetchall()
    kid_rows = conn.execute(
        "SELECT device_ip, category, COUNT(*) c FROM queries"
        " WHERE action = 'blocked' AND ts >= ? AND ts < ?"
        " AND device_ip IN (SELECT ip FROM devices WHERE kid = 1)"
        " GROUP BY device_ip, category ORDER BY c DESC",
        (start_ts, end_ts)).fetchall()
    new_devices = [row for row in devices.values()
                   if not row["named"]
                   and start_ts <= row["first_seen"] < end_ts]
    prev_total = conn.execute(
        "SELECT COUNT(*) c FROM queries WHERE ts >= ? AND ts < ?",
        (prev_start, start_ts)).fetchone()["c"]
    prev_blocked = conn.execute(
        "SELECT COUNT(*) c FROM queries WHERE action = 'blocked'"
        " AND ts >= ? AND ts < ?", (prev_start, start_ts)).fetchone()["c"]
    prev_top = None
    if top_blocked:
        prev_top = conn.execute(
            "SELECT COUNT(*) c FROM queries WHERE action = 'blocked'"
            " AND domain = ? AND device_ip = ?"
            " AND ts >= ? AND ts < ?",
            (top_blocked[0]["domain"], top_blocked[0]["device_ip"],
             prev_start, start_ts)).fetchone()["c"]
    conn.close()

    watchdog_events = []
    events_path = os.path.join(data_dir, "watchdog_events.jsonl")
    if os.path.exists(events_path):
        with open(events_path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if start_ts <= event.get("ts", 0) < end_ts:
                    watchdog_events.append(event)
    down_events = [e for e in watchdog_events if e["kind"] == "down"]

    def device_name(ip):
        row = devices.get(ip)
        return row["name"] if row else "the device at " + ip

    lines = []
    lines.append(f"Home Dome weekly report for {household_name}.")
    lines.append(
        f"The week from {time.strftime('%A, %B %d', time.localtime(start_ts))}"
        f" to {time.strftime('%A, %B %d', time.localtime(end_ts))}.")
    lines.append("")

    if total == 0:
        lines.append("No questions were recorded this week. Either the "
                     "house was away, or nothing was pointed at the "
                     "guardian. If devices were home and online, check "
                     "the router still sends questions here.")
        lines.append("")
        lines.append("Verdict: worth a look.")
        return "\n".join(lines) + "\n"

    lines.append(f"Your devices asked {fmt(total)} questions this week. "
                 f"We stopped {fmt(blocked)} of them before they left "
                 f"the house.")
    lines.append("")

    if upstream_note:
        lines.append(upstream_note)
        lines.append("")

    if prev_total > 0:
        lines.append("Compared with the week before:")
        lines.append(
            f"- Questions {_trend_phrase(total, prev_total)}; "
            f"we stopped {fmt(blocked)}, "
            f"{_trend_phrase(blocked, prev_blocked)}.")
        if top_blocked and prev_top is not None:
            row = top_blocked[0]
            who = describe(row["domain"], descriptions, row["category"])
            if prev_top == 0:
                trend = "did not call at all last week"
            else:
                trend = _trend_phrase(row["c"], prev_top)
            lines.append(
                f"- The loudest stopped caller, "
                f"{device_name(row['device_ip'])} calling {who}, "
                f"{trend}.")
        lines.append("")

    if top_blocked:
        lines.append("The loudest calls we stopped:")
        for row in top_blocked:
            who = describe(row["domain"], descriptions, row["category"])
            lines.append(
                f"- {device_name(row['device_ip'])} tried to call {who} "
                f"{fmt(row['c'])} times. We stopped every one.")
        lines.append("")

    if by_category:
        lines.append("What we stopped, in plain terms:")
        for row in by_category:
            lines.append(f"- {call_phrase(row['c'], row['category'])}.")
        lines.append("")

    if per_device:
        lines.append("Device by device:")
        for row in per_device:
            name = device_name(row["device_ip"])
            lines.append(
                f"- {name} asked {fmt(row['total'])} questions, and we "
                f"stopped {fmt(row['blocked'])} of them.")
        lines.append("")

    if kid_rows:
        lines.append("On the children's devices:")
        kid_totals = {}
        for row in kid_rows:
            kid_totals.setdefault(row["device_ip"], []).append(row)
        for ip, rows in kid_totals.items():
            bits = []
            for row in rows:
                bits.append(call_phrase(row["c"], row["category"]))
            lines.append(
                f"- {device_name(ip)}: we stopped "
                + ", ".join(bits) + ".")
        lines.append("")

    if new_devices:
        for row in new_devices:
            lines.append(
                f"One new thing arrived: a device we have never seen "
                f"joined on {day_name(row['first_seen'])} and started "
                f"asking questions. Its address is {row['ip']} and we "
                f"do not have a name for it yet. If it is yours, give "
                f"it a name in the configuration. If it is not yours, "
                f"that is worth a look on its own.")
        lines.append("")
    else:
        lines.append("No new devices joined this week.")
        lines.append("")

    malware_count = sum(row["c"] for row in by_category
                        if row["category"] == "malware")
    if down_events:
        when = day_name(down_events[0]["ts"])
        lines.append(
            f"One thing to know: the guardian itself was down this "
            f"week. The watchdog caught it on {when} and said so at "
            f"the time. While it was down, questions were not being "
            f"filtered. That gap is named here, not hidden.")
        lines.append("")
    else:
        lines.append("The guardian was awake and answering all week.")
        lines.append("")

    if down_events or malware_count > 0:
        verdict = "worth a look"
    elif new_devices:
        verdict = "a normal week, with one new arrival to name"
    else:
        verdict = "a quiet week"
    lines.append(f"Verdict: {verdict}.")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Home Dome weekly report")
    parser.add_argument("--config", default=None)
    parser.add_argument("--output", default=None,
                        help="file to write (default: data/weekly-report.txt)")
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = args.config or os.path.join(base_dir, "config.json")
    with open(config_path, encoding="utf-8") as fh:
        config = json.load(fh)
    data_dir = os.path.join(
        base_dir, config.get("paths", {}).get("data_dir", "data"))
    with open(os.path.join(base_dir, "descriptions.json"),
              encoding="utf-8") as fh:
        descriptions = json.load(fh)
    descriptions.pop("_comment", None)
    text = generate_report(
        os.path.join(data_dir, "home_dome.db"), data_dir,
        config.get("household", {}).get("name", "this household"),
        descriptions, days=args.days,
        upstream_note=upstream_note_from_config(config))
    output = args.output or os.path.join(data_dir, "weekly-report.txt")
    with open(output, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)


if __name__ == "__main__":
    main()
