"""Home Dome guardian — the DNS door of the house.

A small DNS resolver in the Python standard library, and nothing else.
Every device in the home asks it questions ("where is this name?").
For each question the guardian does exactly three things:

  1. Checks the name against the household's blocking policy. A blocked
     name gets a dead-end answer (0.0.0.0, or "no such name"), so the
     tracker, advert, or worse never gets called.
  2. Forgets nothing else: an allowed question is passed to the one
     upstream resolver the household configured, and the answer is
     handed back untouched.
  3. Writes down the metadata — which device asked, what name, when,
     and whether it was blocked — in a database that never leaves
     this machine.

It never sees, stores, or inspects the content of anyone's traffic.
A DNS question is an address lookup, not a letter; the guardian reads
the envelope's destination line and nothing inside. There is no
telemetry and no phone-home: the only outbound traffic this process
ever makes is the upstream lookup the household configured and, if
configured, alert delivery (alerts.py). The self-test proves it.

New devices: the first question from an address the household has not
named raises a plain-language alert, once. Devices are recognised by
the fixed address the router hands them (see DEPLOY.md on reserving
addresses); a device that changes address will be greeted as new,
which is the safe direction to be wrong.
"""

import json
import os
import socket
import socketserver
import sqlite3
import struct
import threading
import time

QTYPE_NAMES = {1: "A", 2: "NS", 5: "CNAME", 12: "PTR", 15: "MX",
               16: "TXT", 28: "AAAA", 33: "SRV", 65: "HTTPS"}

PROFILES = {
    "family": {
        "all": ["malware", "ads", "trackers", "data-brokers", "adult"],
        "kid_extra": ["social", "gambling"],
    },
    "standard": {
        "all": ["malware", "ads", "trackers", "data-brokers"],
        "kid_extra": [],
    },
    "light": {
        "all": ["malware"],
        "kid_extra": [],
    },
}

CATEGORIES = ["malware", "ads", "trackers", "data-brokers", "adult",
              "social", "gambling"]


# ---------------------------------------------------------------- DNS wire

def parse_question(data):
    """Return (txid, domain, qtype, question_end_offset) or None."""
    if len(data) < 12:
        return None
    txid, flags, qdcount = struct.unpack(">HHH", data[:6])
    if qdcount != 1:
        return None
    pos = 12
    labels = []
    while True:
        if pos >= len(data):
            return None
        length = data[pos]
        if length == 0:
            pos += 1
            break
        if length & 0xC0:
            return None  # compression in a question: not expected, refuse
        pos += 1
        if pos + length > len(data):
            return None
        labels.append(data[pos:pos + length].decode("utf-8", "replace"))
        pos += length
    if pos + 4 > len(data):
        return None
    qtype, _qclass = struct.unpack(">HH", data[pos:pos + 4])
    return txid, ".".join(labels).lower(), qtype, pos + 4


def build_response(txid, question_wire, qtype, mode):
    """Build a blocked answer: 'zero' (0.0.0.0 / ::) or 'nxdomain'."""
    if mode == "nxdomain":
        header = struct.pack(">HHHHHH", txid, 0x8183, 1, 0, 0, 0)
        return header + question_wire
    header = struct.pack(">HHHHHH", txid, 0x8180, 1, 1, 0, 0)
    if qtype == 1:
        rdata = b"\x00\x00\x00\x00"
    elif qtype == 28:
        rdata = b"\x00" * 16
    else:
        header = struct.pack(">HHHHHH", txid, 0x8180, 1, 0, 0, 0)
        return header + question_wire
    answer = struct.pack(">HHHIH", 0xC00C, qtype, 1, 60, len(rdata)) + rdata
    return header + question_wire + answer


def build_local_response(txid, question_wire, qtype):
    """Answer for the guardian's own names (the watchdog's probe)."""
    header = struct.pack(">HHHHHH", txid, 0x8180, 1, 1, 0, 0)
    if qtype == 1:
        rdata = socket.inet_aton("127.0.0.1")
    elif qtype == 28:
        rdata = socket.inet_aton("::1")
    else:
        header = struct.pack(">HHHHHH", txid, 0x8180, 1, 0, 0, 0)
        return header + question_wire
    answer = struct.pack(">HHHIH", 0xC00C, qtype, 1, 60, len(rdata)) + rdata
    return header + question_wire + answer


def build_servfail(txid, question_wire):
    return struct.pack(">HHHHHH", txid, 0x8182, 1, 0, 0, 0) + question_wire


# ---------------------------------------------------------------- policy

class Policy:
    """Suffix-matching blocklists, grouped by category."""

    def __init__(self, blocklist_dir):
        self.by_category = {}
        for category in CATEGORIES:
            path = os.path.join(blocklist_dir, category + ".txt")
            names = set()
            if os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip().lower()
                        if line and not line.startswith("#"):
                            names.add(line.rstrip("."))
            self.by_category[category] = names

    def match(self, domain, categories):
        """Return the category that blocks this domain, or None."""
        domain = domain.lower().rstrip(".")
        parts = domain.split(".")
        suffixes = [".".join(parts[i:]) for i in range(len(parts))]
        for category in categories:
            names = self.by_category.get(category, set())
            for suffix in suffixes:
                if suffix in names:
                    return category
        return None


# ---------------------------------------------------------------- state

class State:
    def __init__(self, db_path):
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS queries (
                ts REAL, device_ip TEXT, domain TEXT, qtype TEXT,
                action TEXT, category TEXT);
            CREATE INDEX IF NOT EXISTS idx_queries_ts ON queries(ts);
            CREATE TABLE IF NOT EXISTS devices (
                ip TEXT PRIMARY KEY, name TEXT, kid INTEGER,
                named INTEGER, first_seen REAL, last_seen REAL);
            """
        )
        self.conn.commit()

    def seed_devices(self, known):
        with self._lock:
            for dev in known:
                self.conn.execute(
                    "INSERT OR IGNORE INTO devices"
                    " (ip, name, kid, named, first_seen, last_seen)"
                    " VALUES (?, ?, ?, 1, ?, ?)",
                    (dev["ip"], dev.get("name", dev["ip"]),
                     1 if dev.get("kid") else 0, time.time(), time.time()))
            self.conn.commit()

    def device(self, ip):
        with self._lock:
            row = self.conn.execute(
                "SELECT ip, name, kid, named FROM devices WHERE ip = ?",
                (ip,)).fetchone()
        if row is None:
            return None
        return {"ip": row[0], "name": row[1], "kid": bool(row[2]),
                "named": bool(row[3])}

    def register_device(self, ip):
        """First sighting of an unnamed device. Returns True if new."""
        with self._lock:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO devices"
                " (ip, name, kid, named, first_seen, last_seen)"
                " VALUES (?, ?, 0, 0, ?, ?)",
                (ip, "the device at " + ip, time.time(), time.time()))
            self.conn.commit()
            return cur.rowcount == 1

    def touch_device(self, ip):
        with self._lock:
            self.conn.execute(
                "UPDATE devices SET last_seen = ? WHERE ip = ?",
                (time.time(), ip))
            self.conn.commit()

    def log_query(self, device_ip, domain, qtype_name, action, category):
        with self._lock:
            self.conn.execute(
                "INSERT INTO queries VALUES (?, ?, ?, ?, ?, ?)",
                (time.time(), device_ip, domain, qtype_name, action,
                 category))
            self.conn.commit()


# ---------------------------------------------------------------- guardian

class Guardian:
    def __init__(self, config, base_dir, dispatcher=None):
        self.config = config
        self.base_dir = base_dir
        rcfg = config.get("resolver", {})
        self.bind = rcfg.get("bind", "0.0.0.0")
        self.port = int(rcfg.get("port", 53))
        self.upstream = rcfg.get("upstream_dns", "9.9.9.9")
        self.upstream_port = int(rcfg.get("upstream_port", 53))
        # DNS runs over both UDP and TCP (RFC 7766 makes TCP support
        # mandatory for resolvers); the upstream transport is the
        # household's choice, defaulting to UDP.
        self.upstream_transport = rcfg.get("upstream_transport", "udp")
        self.upstream_tcp_port = int(
            rcfg.get("upstream_tcp_port", self.upstream_port))
        self.block_response = rcfg.get("block_response", "zero")
        profile_name = config.get("profile", {}).get("name", "family")
        self.profile = PROFILES.get(profile_name, PROFILES["family"])
        self.probe_domain = config.get("watchdog", {}).get(
            "probe_domain", "home.dome").lower()
        data_dir = os.path.join(
            base_dir, config.get("paths", {}).get("data_dir", "data"))
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        self.policy = Policy(os.path.join(base_dir, "blocklists"))
        self.state = State(os.path.join(data_dir, "home_dome.db"))
        self.state.seed_devices(config.get("devices", {}).get("known", []))
        if dispatcher is None:
            from alerts import AlertDispatcher
            dispatcher = AlertDispatcher(config.get("alerts", {}), data_dir)
        self.alerts = dispatcher
        self._server = None
        self._tcp_server = None
        self._threads = []
        self._stopped = threading.Event()

    # -- core decision, shared by the server and the self-test ---------
    def handle_query(self, data, client_ip):
        parsed = parse_question(data)
        if parsed is None:
            return None
        txid, domain, qtype, qend = parsed
        question_wire = data[12:qend]
        qtype_name = QTYPE_NAMES.get(qtype, str(qtype))

        device = self.state.device(client_ip)
        if device is None:
            if self.state.register_device(client_ip):
                self.alerts.fire(
                    "new-device", client_ip,
                    f"A new device joined the network and started asking "
                    f"questions. Its address is {client_ip} and we do not "
                    f"have a name for it yet. If it is not yours, check "
                    f"your router's device list.",
                    severity="medium")
            device = self.state.device(client_ip)
        self.state.touch_device(client_ip)

        # The guardian's own names are answered locally, never forwarded.
        if domain == self.probe_domain or domain.endswith(
                "." + self.probe_domain):
            self.state.log_query(client_ip, domain, qtype_name,
                                 "local", None)
            return build_local_response(txid, question_wire, qtype)

        categories = list(self.profile["all"])
        if device and device["kid"]:
            categories += self.profile["kid_extra"]
        category = self.policy.match(domain, categories)
        if category:
            self.state.log_query(client_ip, domain, qtype_name,
                                 "blocked", category)
            return build_response(txid, question_wire, qtype,
                                  self.block_response)

        self.state.log_query(client_ip, domain, qtype_name,
                             "allowed", None)
        return self._forward(data, txid, question_wire)

    def _forward(self, data, txid, question_wire):
        if self.upstream_transport == "tcp":
            return self._forward_tcp(data, txid, question_wire)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(5.0)
            sock.sendto(data, (self.upstream, self.upstream_port))
            response, _ = sock.recvfrom(65535)
            return response
        except OSError:
            return build_servfail(txid, question_wire)
        finally:
            sock.close()

    def _forward_tcp(self, data, txid, question_wire):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(5.0)
            sock.connect((self.upstream, self.upstream_tcp_port))
            sock.sendall(struct.pack(">H", len(data)) + data)
            length = b""
            while len(length) < 2:
                chunk = sock.recv(2 - len(length))
                if not chunk:
                    return build_servfail(txid, question_wire)
                length += chunk
            (size,) = struct.unpack(">H", length)
            response = b""
            while len(response) < size:
                chunk = sock.recv(size - len(response))
                if not chunk:
                    break
                response += chunk
            return response or build_servfail(txid, question_wire)
        except OSError:
            return build_servfail(txid, question_wire)
        finally:
            sock.close()

    # -- server lifecycle ------------------------------------------------
    def start(self):
        self._stopped.clear()
        guardian = self

        class UDPHandler(socketserver.BaseRequestHandler):
            def handle(self):
                data, sock = self.request
                response = guardian.handle_query(
                    data, self.client_address[0])
                if response is not None:
                    sock.sendto(response, self.client_address)

        class TCPHandler(socketserver.BaseRequestHandler):
            def handle(self):
                while True:
                    header = self.request.recv(2)
                    if len(header) < 2:
                        return
                    (size,) = struct.unpack(">H", header)
                    data = b""
                    while len(data) < size:
                        chunk = self.request.recv(size - len(data))
                        if not chunk:
                            return
                        data += chunk
                    response = guardian.handle_query(
                        data, self.client_address[0])
                    if response is not None:
                        self.request.sendall(
                            struct.pack(">H", len(response)) + response)

        self._server = socketserver.ThreadingUDPServer(
            (self.bind, self.port), UDPHandler)
        self._server.daemon_threads = True
        self._tcp_server = socketserver.ThreadingTCPServer(
            (self.bind, self.port), TCPHandler)
        self._tcp_server.daemon_threads = True
        self._tcp_server.allow_reuse_address = True
        for server in (self._server, self._tcp_server):
            thread = threading.Thread(
                target=server.serve_forever,
                kwargs={"poll_interval": 0.1}, daemon=True)
            thread.start()
            self._threads.append(thread)
        beat = threading.Thread(target=self._heartbeat, daemon=True)
        beat.start()
        self._threads.append(beat)
        self.alerts.fire("guardian-started", "guardian",
                         "The guardian is on duty and answering questions.",
                         severity="info")

    def _heartbeat(self):
        interval = float(self.config.get("watchdog", {}).get(
            "heartbeat_seconds", 10))
        path = os.path.join(self.data_dir, "heartbeat.json")
        while not self._stopped.is_set():
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"ts": time.time(), "pid": os.getpid()}, fh)
            self._stopped.wait(interval)

    def stop(self):
        self._stopped.set()
        for server in (self._server, self._tcp_server):
            if server is not None:
                server.shutdown()
                server.server_close()
        self._server = None
        self._tcp_server = None
        self.alerts.fire("guardian-stopped", "guardian",
                         "The guardian has stopped. The watchdog will "
                         "notice and say so.", severity="medium")


def load_config(base_dir):
    with open(os.path.join(base_dir, "config.json"),
              encoding="utf-8") as fh:
        return json.load(fh)


def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    guardian = Guardian(load_config(base_dir), base_dir)
    guardian.start()
    print(f"Home Dome guardian listening on "
          f"{guardian.bind}:{guardian.port} "
          f"(upstream {guardian.upstream}). Ctrl-C to stop.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        guardian.stop()


if __name__ == "__main__":
    main()
