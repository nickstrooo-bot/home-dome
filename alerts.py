"""Home Dome alert dispatcher.

Alerts are how the guardian speaks up between weekly reports: a new
device, a watchdog failure, a guardian restart. Delivery is local
first — a JSON-lines file and a plain-language text log, both inside
the home. The only optional external delivery is a single webhook the
household configures itself; blank means disabled, and nothing else in
this project makes an outbound connection except the configured
upstream DNS resolver (see guardian.py).

Dedupe: a repeat alert of the same kind about the same subject inside
the window is counted, not re-sent, so a flapping device cannot shout
the household down.
"""

import json
import os
import threading
import time
import urllib.request

KIND_LABELS = {
    "new-device": "New device",
    "watchdog-down": "Guardian not answering",
    "watchdog-recovered": "Guardian recovered",
    "guardian-started": "Guardian started",
    "guardian-stopped": "Guardian stopped",
    "list-problem": "Blocking list problem",
    "disk-low": "Disk space low",
    "ipv6-unavailable": "IPv6 not covered",
}


class AlertDispatcher:
    def __init__(self, cfg, data_dir):
        self.file_enabled = cfg.get("file", True)
        self.webhook_url = (cfg.get("webhook_url") or "").strip()
        self.dedupe_window = float(cfg.get("dedupe_window_seconds", 3600))
        self.data_dir = data_dir
        self.jsonl_path = os.path.join(data_dir, "alerts.jsonl")
        self.text_path = os.path.join(data_dir, "alerts.txt")
        self._seen = {}  # (kind, subject) -> [last_sent_ts, suppressed_count]
        self._lock = threading.Lock()
        os.makedirs(data_dir, exist_ok=True)

    def fire(self, kind, subject, message, severity="info"):
        """Record an alert. Returns True if it was delivered (not deduped)."""
        now = time.time()
        key = (kind, subject)
        with self._lock:
            last = self._seen.get(key)
            if last and now - last[0] < self.dedupe_window:
                last[1] += 1
                return False
            suppressed = last[1] if last else 0
            self._seen[key] = [now, 0]
        record = {
            "ts": now,
            "kind": kind,
            "subject": subject,
            "severity": severity,
            "message": message,
            # "detail" is the Phase 1 name for the message text; it
            # stays in the record so older readers keep working.
            "detail": message,
            "suppressed_repeats": suppressed,
        }
        if self.file_enabled:
            with open(self.jsonl_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
            label = KIND_LABELS.get(kind, kind)
            with open(self.text_path, "a", encoding="utf-8") as fh:
                fh.write(f"[{stamp}] {label}: {message}\n")
        if self.webhook_url:
            self._post_webhook(record)
        return True

    def _post_webhook(self, record):
        # The household's own chosen destination is the only external
        # address this module ever contacts. Failures are swallowed on
        # purpose: the file copy is the record of truth, and a dead
        # webhook must never take the guardian down with it.
        try:
            req = urllib.request.Request(
                self.webhook_url,
                data=json.dumps(record).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=5).close()
        except Exception:
            pass
