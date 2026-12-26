"""Regenerate sample-report.txt from the fictional Hartley weeks.

    python3 make_sample.py

Runs two simulated weeks (fixture_week.py) through a throwaway
guardian with a pretend upstream on loopback, and generates the
weekly report for the second week — so the sample shows the
week-before comparison lines a real household sees from its
second week on. The Hartleys' upstream is the installer's default
(Quad9, encrypted), which is what the report's upstream line
names; the mechanics run against the loopback fake, as in the
self-test. Nothing leaves the machine and no real household is
involved — the Hartleys are invented, and so are their weeks.
"""

import datetime
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fixture_week
import guardian as guardian_mod
import report as report_mod


def main():
    base = os.path.dirname(os.path.abspath(__file__))
    tmp = tempfile.mkdtemp(prefix="home-dome-sample-")
    upstream = fixture_week.FakeUpstream().start()
    try:
        config = {
            "household": {"name": "the Hartley family"},
            "profile": {"name": "family"},
            "resolver": {"bind": "127.0.0.1", "bind_ipv6": "",
                         "port": 0,
                         "upstream_dns": "127.0.0.1",
                         "upstream_port": upstream.port,
                         "upstream_transport": "tcp",
                         "upstream_tcp_port": upstream.tcp_port,
                         "block_response": "zero"},
            "alerts": {"file": True, "webhook_url": "",
                       "dedupe_window_seconds": 3600},
            "watchdog": {"probe_domain": "home.dome"},
            "paths": {"data_dir": tmp},
            "devices": {"known": [
                {"ip": fixture_week.TV, "name": "Living room TV", "kid": False},
                {"ip": fixture_week.TABLET, "name": "Wren's tablet", "kid": True},
                {"ip": fixture_week.PHONE, "name": "Alex's phone", "kid": False},
                {"ip": fixture_week.LAPTOP, "name": "Jordan's laptop", "kid": False},
                {"ip": fixture_week.DOORBELL, "name": "Front doorbell", "kid": False},
            ]},
        }
        guard = guardian_mod.Guardian(config, base)
        week1_start = datetime.datetime(2026, 12, 7, 8, 0).timestamp()
        week2_start = datetime.datetime(2026, 12, 14, 8, 0).timestamp()
        fixture_week.run_week(guard, week1_start)
        fixture_week.run_week(guard, week2_start,
                              plan=fixture_week.week_plan_2())
        with open(os.path.join(base, "descriptions.json"),
                  encoding="utf-8") as fh:
            descriptions = json.load(fh)
        descriptions.pop("_comment", None)
        note = report_mod.upstream_note_from_config({
            "resolver": {"upstream_dns": "9.9.9.9",
                         "upstream_transport": "dot",
                         "upstream_label": "Quad9"}})
        text = report_mod.generate_report(
            os.path.join(tmp, "home_dome.db"), tmp,
            "the Hartley family", descriptions,
            end_ts=week2_start + 7 * 86400, upstream_note=note)
    finally:
        upstream.stop()
    out = os.path.join(base, "sample-report.txt")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"Wrote {out}\n")
    print(text)


if __name__ == "__main__":
    main()
