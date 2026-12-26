"""Home Dome retention — the diary expires.

The household's question log is a diary, even though it is only
metadata: it sketches when people wake, what the TV calls, when
the house is empty. The owner's law says the data is the
household's; Phase 1.5 adds that it is also *brief* by default.

The rule: detail rows live for `detail_days` (default 56 — eight
weeks, long enough for the weekly report and its week-before
comparison). Before a row older than that is deleted, it is
folded into a weekly aggregate — counts by week, device, action
and category, with no domains and no timestamps finer than the
week. Aggregates are small and keep the shape of history ("the
spring was louder than the winter") without keeping the diary.

Pruning runs at guardian startup and then daily, from the
guardian's heartbeat thread; it can also be run by hand:

    python3 retention.py

It never touches the current week, and it is idempotent: running
it twice changes nothing the second time.
"""

import argparse
import json
import os
import sqlite3
import time

WEEK = 7 * 86400


def ensure_tables(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS weekly_aggregates (
            week_start REAL, device_ip TEXT, action TEXT,
            category TEXT, n INTEGER,
            PRIMARY KEY (week_start, device_ip, action, category));
        """
    )
    conn.commit()


def prune_database(db_path, detail_days=56, now=None):
    """Fold detail older than the cutoff into aggregates, then delete it.

    Returns (rows_folded, rows_deleted).
    """
    now = now or time.time()
    cutoff = now - float(detail_days) * 86400
    conn = sqlite3.connect(db_path)
    try:
        ensure_tables(conn)
        old = conn.execute(
            "SELECT COUNT(*) FROM queries WHERE ts < ?",
            (cutoff,)).fetchone()[0]
        if old == 0:
            return (0, 0)
        conn.execute(
            """
            INSERT INTO weekly_aggregates
                (week_start, device_ip, action, category, n)
            SELECT CAST(ts / ? AS INTEGER) * ?, device_ip, action,
                   COALESCE(category, ''), COUNT(*)
            FROM queries WHERE ts < ?
            GROUP BY 1, device_ip, action, category
            ON CONFLICT(week_start, device_ip, action, category)
            DO UPDATE SET n = n + excluded.n
            """,
            (WEEK, WEEK, cutoff))
        conn.execute("DELETE FROM queries WHERE ts < ?", (cutoff,))
        conn.commit()
        return (old, old)
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(
        description="Home Dome retention pruning")
    parser.add_argument("--config", default=None)
    args = parser.parse_args()
    base_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = args.config or os.path.join(base_dir, "config.json")
    with open(config_path, encoding="utf-8") as fh:
        config = json.load(fh)
    data_dir = os.path.join(
        base_dir, config.get("paths", {}).get("data_dir", "data"))
    days = float(config.get("retention", {}).get("detail_days", 56))
    folded, deleted = prune_database(
        os.path.join(data_dir, "home_dome.db"), days)
    print(f"Retention: folded and deleted {deleted:,} old detail "
          f"rows (detail kept for {days:.0f} days).")


if __name__ == "__main__":
    main()
