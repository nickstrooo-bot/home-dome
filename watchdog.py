"""Home Dome watchdog — the guardian's guardian.

The CUJO lesson, written into code: a protection box that dies
silently is worse than none, because the household believes it is
protected. So the guardian is watched by something simpler than
itself, and the watchdog's whole job is to refuse silence:

  * It asks the guardian a real DNS question (the guardian's own name,
    which the guardian answers itself — the probe never leaves the
    house) and checks the heartbeat file.
  * One failed check is a suspicion. Two in a row is a fact, and a
    fact gets an alert, immediately, in plain language.
  * If a restart command is configured, it runs it — once per outage —
    and a recovery alert follows when the guardian answers again.
  * The failure is also written into the data the weekly report reads,
    so a dead week can never be reported as a quiet week.

The watchdog makes exactly one kind of network call: a DNS question
to the guardian on this machine. Nothing else, ever.
"""

import json
import os
import shutil
import socket
import struct
import subprocess
import time


def _probe_packet(domain):
    txid = 0x444D
    header = struct.pack(">HHHHHH", txid, 0x0100, 1, 0, 0, 0)
    qname = b"".join(bytes([len(part)]) + part.encode()
                     for part in domain.split(".")) + b"\x00"
    return txid, header + qname + struct.pack(">HH", 1, 1)


def probe(host, port, domain, timeout=3.0):
    """Ask the guardian its own name. True if it answers correctly.

    Tries UDP first, then TCP — the guardian speaks both, and a
    household tool should not declare a death on one transport's
    bad day.
    """
    txid, packet = _probe_packet(domain)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout)
        sock.sendto(packet, (host, port))
        response, _ = sock.recvfrom(4096)
        if _valid_answer(response, txid):
            return True
    except OSError:
        pass
    finally:
        sock.close()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect((host, port))
        sock.sendall(struct.pack(">H", len(packet)) + packet)
        header = sock.recv(2)
        if len(header) < 2:
            return False
        (size,) = struct.unpack(">H", header)
        response = b""
        while len(response) < size:
            chunk = sock.recv(size - len(response))
            if not chunk:
                break
            response += chunk
        return _valid_answer(response, txid)
    except OSError:
        return False
    finally:
        sock.close()


def _valid_answer(response, txid):
    if len(response) < 12:
        return False
    rid, flags, _qd, ancount = struct.unpack(">HHHH", response[:8])
    return rid == txid and bool(flags & 0x8000) and ancount >= 1


class Watchdog:
    def __init__(self, config, base_dir, dispatcher=None, restart=None):
        self.config = config
        wcfg = config.get("watchdog", {})
        rcfg = config.get("resolver", {})
        self.host = "127.0.0.1"
        self.port = int(rcfg.get("port", 53))
        self.probe_domain = wcfg.get("probe_domain", "home.dome")
        self.interval = float(wcfg.get("probe_interval_seconds", 30))
        self.heartbeat_max_age = float(
            wcfg.get("heartbeat_seconds", 10)) * 4
        self.disk_min_free_mb = float(
            wcfg.get("disk_min_free_mb", 250))
        data_dir = os.path.join(
            base_dir, config.get("paths", {}).get("data_dir", "data"))
        self.data_dir = data_dir
        self.heartbeat_path = os.path.join(data_dir, "heartbeat.json")
        self.events_path = os.path.join(data_dir, "watchdog_events.jsonl")
        if dispatcher is None:
            from alerts import AlertDispatcher
            dispatcher = AlertDispatcher(config.get("alerts", {}), data_dir)
        self.alerts = dispatcher
        # restart: a callable, or a shell command string from config.
        self.restart = restart
        if self.restart is None:
            cmd = wcfg.get("restart_command", "")
            if cmd:
                self.restart = lambda: subprocess.run(
                    cmd, shell=True, timeout=60, check=False)
        self._failures = 0
        self._down = False
        self._restarted_for_this_outage = False

    def _heartbeat_fresh(self):
        try:
            with open(self.heartbeat_path, encoding="utf-8") as fh:
                beat = json.load(fh)
            return time.time() - float(beat["ts"]) <= self.heartbeat_max_age
        except (OSError, ValueError, KeyError):
            return False

    def _record_event(self, kind, detail):
        os.makedirs(self.data_dir, exist_ok=True)
        with open(self.events_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(
                {"ts": time.time(), "kind": kind, "detail": detail}) + "\n")

    def check_once(self):
        """One health check. Returns 'up', 'suspect', or 'down'."""
        alive = probe(self.host, self.port, self.probe_domain) \
            and self._heartbeat_fresh()
        if alive:
            if self._down:
                self._down = False
                self._restarted_for_this_outage = False
                self._record_event("recovered", "guardian answering again")
                self.alerts.fire(
                    "watchdog-recovered", "guardian",
                    "Good news: the guardian is answering again and the "
                    "house is covered.", severity="info")
            self._failures = 0
            return "up"
        self._failures += 1
        if self._failures < 2:
            return "suspect"
        if not self._down:
            self._down = True
            self._record_event("down", "two failed checks in a row")
            self.alerts.fire(
                "watchdog-down", "guardian",
                "The guardian has stopped answering. Until it is back, "
                "questions are not being filtered and nothing is being "
                "written down. Check the Home Dome machine is on, then "
                "restart the guardian (see DEPLOY.md). This failure "
                "will also be named in the weekly report.",
                severity="high")
        if self.restart is not None and not self._restarted_for_this_outage:
            self._restarted_for_this_outage = True
            try:
                self.restart()
                self._record_event("restart-attempted",
                                   "restart hook ran")
            except Exception as exc:  # a failed restart is still reported
                self._record_event("restart-failed", str(exc))
        return "down"

    def check_disk(self):
        """Is the diary in danger of filling the disk?

        Retention (retention.py) expires old detail before this
        should ever matter; this is the backstop that speaks before
        a full disk can kill the guardian. Returns 'ok', 'low', or
        None if the disk cannot be read.
        """
        try:
            free_mb = shutil.disk_usage(self.data_dir).free / (1024 * 1024)
        except OSError:
            return None
        if free_mb < self.disk_min_free_mb:
            self.alerts.fire(
                "disk-low", "guardian-machine",
                f"The machine the guardian lives on is nearly out "
                f"of disk space: about {free_mb:,.0f} megabytes "
                f"free. If the disk fills, the guardian cannot "
                f"write its log and will stop. Free some space, or "
                f"shorten how long the diary is kept "
                f"(retention.detail_days in config.json).",
                severity="high")
            return "low"
        return "ok"

    def _write_own_heartbeat(self):
        """Stamp the watchdog's own heartbeat file.

        The guardian has a heartbeat; the watchdog needs one too,
        or nothing can prove the watcher itself is awake. The
        self-check (selfcheck.py) reads this file. Best effort: a
        failed stamp must never kill the watchdog.
        """
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            path = os.path.join(self.data_dir,
                                "watchdog-heartbeat.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"ts": time.time(), "pid": os.getpid()}, fh)
        except OSError:
            pass

    def run_forever(self):
        while True:
            self._write_own_heartbeat()
            self.check_once()
            self.check_disk()
            time.sleep(self.interval)


def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    from guardian import load_config
    watchdog = Watchdog(load_config(base_dir), base_dir)
    print("Home Dome watchdog on duty. Ctrl-C to stop.")
    try:
        watchdog.run_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
