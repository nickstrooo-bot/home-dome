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

The policy has two layers. The household's own lists live in
blocklists/ — small, readable, editable, with an allowlist that
beats everything. Beneath them sits a bundled snapshot of public
curated lists (lists/current/, assembled from public sources with
their provenance recorded in lists/PROVENANCE.md) — over a million
domains, integrity-checked against its manifest before it is
trusted. A snapshot that fails its check is not loaded at all; the
guardian runs on the household's lists and says so in an alert.

Phase 1.5 hardening, in brief: answers are cached for exactly as
long as their TTL allows; the upstream can be reached over an
encrypted DNS-over-TLS connection when the household chooses one;
the guardian listens on IPv6 as well as IPv4; its worker threads
are bounded, so a flood cannot grow it without limit; children's
devices can be pointed at the search engines' own safe versions
(SafeSearch forcing, off unless chosen); the guardian asks its
upstream to do DNSSEC validation and passes the answer through —
it does not verify signatures itself, and README.md says so in
those words; and the household log prunes itself — detail expires
after eight weeks by default and only weekly counts survive
(retention.py). Malformed packets can never crash it: the whole
decision path is armoured, and the self-test fuzzes it.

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
import ssl
import struct
import threading
import time

QTYPE_NAMES = {1: "A", 2: "NS", 5: "CNAME", 12: "PTR", 15: "MX",
               16: "TXT", 28: "AAAA", 33: "SRV", 65: "HTTPS"}

PROFILES = {
    "family": {
        "all": ["malware", "ads", "trackers", "data-brokers", "adult",
                "ads-trackers"],
        "kid_extra": ["social", "gambling"],
    },
    "standard": {
        "all": ["malware", "ads", "trackers", "data-brokers",
                "ads-trackers"],
        "kid_extra": [],
    },
    "light": {
        "all": ["malware"],
        "kid_extra": [],
    },
}

CATEGORIES = ["malware", "ads", "trackers", "data-brokers", "adult",
              "social", "gambling", "ads-trackers"]

# SafeSearch forcing (the standard DNS CNAME technique): for a
# child's device, these names are answered with a signpost to the
# service's own safe version. The guardian does not filter search
# results — it cannot see them — it flips the search engine's own
# safe switch, the way the search engines document for schools and
# families. Off unless the household turns it on.
SAFESEARCH_TARGETS = {
    "google.com": "forcesafesearch.google.com",
    "www.google.com": "forcesafesearch.google.com",
    "www.google.co.uk": "forcesafesearch.google.com",
    "www.google.de": "forcesafesearch.google.com",
    "www.google.fr": "forcesafesearch.google.com",
    "www.google.ca": "forcesafesearch.google.com",
    "www.google.com.au": "forcesafesearch.google.com",
    "www.google.co.in": "forcesafesearch.google.com",
    "www.google.com.br": "forcesafesearch.google.com",
    "www.google.co.jp": "forcesafesearch.google.com",
    "www.google.it": "forcesafesearch.google.com",
    "www.google.es": "forcesafesearch.google.com",
    "www.google.nl": "forcesafesearch.google.com",
    "www.google.com.mx": "forcesafesearch.google.com",
    "www.google.pl": "forcesafesearch.google.com",
    "www.google.ch": "forcesafesearch.google.com",
    "www.google.be": "forcesafesearch.google.com",
    "www.google.at": "forcesafesearch.google.com",
    "www.google.se": "forcesafesearch.google.com",
    "www.google.no": "forcesafesearch.google.com",
    "www.google.dk": "forcesafesearch.google.com",
    "www.google.fi": "forcesafesearch.google.com",
    "www.google.ie": "forcesafesearch.google.com",
    "www.google.pt": "forcesafesearch.google.com",
    "www.google.gr": "forcesafesearch.google.com",
    "www.google.com.ar": "forcesafesearch.google.com",
    "www.google.co.za": "forcesafesearch.google.com",
    "www.google.com.tr": "forcesafesearch.google.com",
    "www.google.co.kr": "forcesafesearch.google.com",
    "www.google.com.tw": "forcesafesearch.google.com",
    "www.google.com.hk": "forcesafesearch.google.com",
    "www.google.com.sg": "forcesafesearch.google.com",
    "www.google.com.ph": "forcesafesearch.google.com",
    "www.google.co.id": "forcesafesearch.google.com",
    "www.google.com.my": "forcesafesearch.google.com",
    "www.google.co.th": "forcesafesearch.google.com",
    "www.google.com.vn": "forcesafesearch.google.com",
    "www.google.com.co": "forcesafesearch.google.com",
    "www.google.com.pe": "forcesafesearch.google.com",
    "www.google.cl": "forcesafesearch.google.com",
    "www.google.com.sa": "forcesafesearch.google.com",
    "www.google.ae": "forcesafesearch.google.com",
    "www.google.com.eg": "forcesafesearch.google.com",
    "www.google.co.il": "forcesafesearch.google.com",
    "www.google.com.ng": "forcesafesearch.google.com",
    "www.google.co.ke": "forcesafesearch.google.com",
    "www.youtube.com": "restrictmoderate.youtube.com",
    "m.youtube.com": "restrictmoderate.youtube.com",
    "youtubei.googleapis.com": "restrictmoderate.youtube.com",
    "www.youtube-nocookie.com": "restrictmoderate.youtube.com",
    "www.bing.com": "strict.bing.com",
    "duckduckgo.com": "safe.duckduckgo.com",
    "www.duckduckgo.com": "safe.duckduckgo.com",
}


# ---------------------------------------------------------------- DNS wire

def parse_question(data):
    """Return (txid, domain, qtype, qclass, question_end) or None."""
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
    qtype, qclass = struct.unpack(">HH", data[pos:pos + 4])
    return txid, ".".join(labels).lower(), qtype, qclass, pos + 4


def _skip_name(data, pos):
    """Offset just past the name at pos, or None if malformed."""
    steps = 0
    while True:
        if pos >= len(data):
            return None
        length = data[pos]
        if length == 0:
            return pos + 1
        if length & 0xC0 == 0xC0:
            return pos + 2 if pos + 2 <= len(data) else None
        if length & 0xC0:
            return None
        pos += 1 + length
        steps += 1
        if steps > 128:
            return None


def request_validation(data):
    """A copy of the query with the DNSSEC DO bit set.

    This is the honest limit of what the standard library offers:
    the guardian *asks* its upstream to validate (the DO bit in an
    EDNS OPT record, added if the query has none) and passes the
    upstream's answer — including its AD bit — through untouched.
    It does not verify signatures itself. On anything unexpected,
    the packet is returned unchanged.
    """
    try:
        if len(data) < 12:
            return data
        _txid, _flags, qd, an, ns, ar = struct.unpack(
            ">HHHHHH", data[:12])
        if qd != 1:
            return data
        parsed = parse_question(data)
        if parsed is None:
            return data
        pos = parsed[4]
        for _ in range(an + ns):
            pos = _skip_name(data, pos)
            if pos is None or pos + 10 > len(data):
                return data
            rdlen = struct.unpack(">H", data[pos + 8:pos + 10])[0]
            pos += 10 + rdlen
        for _ in range(ar):
            start = _skip_name(data, pos)
            if start is None or start + 10 > len(data):
                return data
            rtype = struct.unpack(">H", data[start:start + 2])[0]
            rdlen = struct.unpack(">H", data[start + 8:start + 10])[0]
            if rtype == 41:  # OPT: set DO (bit 15 of the TTL's flags)
                ttl = struct.unpack(
                    ">I", data[start + 4:start + 8])[0]
                new = bytearray(data)
                struct.pack_into(">I", new, start + 4, ttl | 0x8000)
                return bytes(new)
            pos = start + 10 + rdlen
        opt = b"\x00" + struct.pack(">HHIH", 41, 1232, 0x00008000, 0)
        new = bytearray(data)
        struct.pack_into(">H", new, 10, ar + 1)
        return bytes(new) + opt
    except (struct.error, IndexError):
        return data


def response_min_ttl(data):
    """Smallest TTL among the answers, or None if not cacheable.

    Only a clean NOERROR response with answers and no truncation
    bit is cacheable. Never raises — a malformed response simply
    is not cached.
    """
    try:
        if len(data) < 12:
            return None
        _txid, flags, qd, an = struct.unpack(">HHHH", data[:8])
        if not flags & 0x8000 or flags & 0x0200 or flags & 0x000F:
            return None
        if an == 0:
            return None
        pos = 12
        for _ in range(qd):
            pos = _skip_name(data, pos)
            if pos is None or pos + 4 > len(data):
                return None
            pos += 4
        ttls = []
        for _ in range(an):
            pos = _skip_name(data, pos)
            if pos is None or pos + 10 > len(data):
                return None
            ttls.append(struct.unpack(">I", data[pos + 4:pos + 8])[0])
            rdlen = struct.unpack(">H", data[pos + 8:pos + 10])[0]
            pos += 10 + rdlen
            if pos > len(data):
                return None
        return min(ttls) if ttls else None
    except (struct.error, IndexError):
        return None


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


def _encode_name(domain):
    return b"".join(bytes([len(part)]) + part.encode()
                    for part in domain.split(".")) + b"\x00"


def build_cname_response(txid, question_wire, target):
    """A SafeSearch signpost: 'the safe version lives over there.'

    Only the CNAME is returned; the device then asks for the safe
    name itself, which the guardian allows through like any other
    allowed name. That is the standard technique the search
    engines document for schools and families.
    """
    header = struct.pack(">HHHHHH", txid, 0x8180, 1, 1, 0, 0)
    rdata = _encode_name(target)
    answer = struct.pack(">HHHIH", 0xC00C, 5, 1, 300, len(rdata)) + rdata
    return header + question_wire + answer


def build_servfail(txid, question_wire):
    return struct.pack(">HHHHHH", txid, 0x8182, 1, 0, 0, 0) + question_wire


# ---------------------------------------------------------------- cache

class ResponseCache:
    """TTL-respecting cache for answers the upstream gave.

    An answer is kept for exactly the shortest TTL it carries, and
    not a second longer; the transaction id is rewritten on the
    way out. Blocked and local answers are never cached — policy
    is the household's to change, and the cache must not outvote
    it. Bounded: at capacity it sheds its oldest tenth rather
    than growing.
    """

    def __init__(self, max_entries=10000):
        self.max_entries = max(0, int(max_entries))
        self._entries = {}
        self._lock = threading.Lock()

    def get(self, key, txid):
        if not self.max_entries:
            return None
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expiry, response = entry
            if expiry <= time.time():
                del self._entries[key]
                return None
            return struct.pack(">H", txid) + response[2:]

    def put(self, key, response):
        if not self.max_entries or response is None:
            return
        ttl = response_min_ttl(response)
        if ttl is None or ttl <= 0:
            return
        with self._lock:
            if len(self._entries) >= self.max_entries:
                shed = max(1, self.max_entries // 10)
                for old in list(self._entries)[:shed]:
                    del self._entries[old]
            self._entries[key] = (time.time() + ttl, response)


# ---------------------------------------------------------------- policy

def _read_name_file(path):
    names = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip().lower()
                if line and not line.startswith("#"):
                    names.add(line.rstrip("."))
    return names


class Policy:
    """Blocking policy: the household's lists over the bundled snapshot.

    The household's own files (blocklists/, one readable text file
    per category) are merged over the bundled curated snapshot
    (lists/current/). The household's allowlist
    (blocklists/allowlist.txt) beats every list, bundled or not.
    A bundled snapshot that fails its integrity check is refused
    whole — load_errors says why, and the guardian alerts on it.
    """

    def __init__(self, blocklist_dir, lists_dir=None):
        self.by_category = {}
        for category in CATEGORIES:
            self.by_category[category] = _read_name_file(
                os.path.join(blocklist_dir, category + ".txt"))
        self.allowlist = _read_name_file(
            os.path.join(blocklist_dir, "allowlist.txt"))
        self.bundled_total = 0
        self.bundled_manifest = None
        self.load_errors = []
        if lists_dir is not None:
            import listload
            by_category, manifest, problems = listload.load_set(
                os.path.join(lists_dir, "current"))
            if problems:
                self.load_errors = problems
            elif by_category:
                for category, names in by_category.items():
                    self.by_category.setdefault(
                        category, set()).update(names)
                self.bundled_total = int(
                    manifest.get("total_domains", 0))
                self.bundled_manifest = manifest

    @staticmethod
    def _suffix_match(domain, names):
        parts = domain.lower().rstrip(".").split(".")
        return any(".".join(parts[i:]) in names
                   for i in range(len(parts)))

    def allowed(self, domain):
        """True if the household's allowlist names this domain."""
        return bool(self.allowlist) and self._suffix_match(
            domain, self.allowlist)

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
            CREATE TABLE IF NOT EXISTS weekly_aggregates (
                week_start REAL, device_ip TEXT, action TEXT,
                category TEXT, n INTEGER,
                PRIMARY KEY (week_start, device_ip, action, category));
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


# ---------------------------------------------------------------- servers

class BoundedThreadingMixIn(socketserver.ThreadingMixIn):
    """Threading with a ceiling: a flood sheds load, never memory.

    At most `max_workers` questions are being answered at once
    (the Guardian sets one shared semaphore on every server it
    runs). A request that arrives when the pool is full is dropped
    — for UDP that is the protocol's own expectation; for TCP the
    connection is closed — rather than queued without limit.
    """

    daemon_threads = True
    block_on_close = False
    max_workers = 64
    _sem = None

    def process_request(self, request, client_address):
        sem = self._sem
        if sem is not None and not sem.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            thread = threading.Thread(
                target=self._serve_thread,
                args=(request, client_address))
            thread.daemon = True
            thread.start()
        except Exception:
            if sem is not None:
                sem.release()
            raise

    def _serve_thread(self, request, client_address):
        try:
            self.process_request_thread(request, client_address)
        finally:
            if self._sem is not None:
                self._sem.release()


class _UDPServerV4(BoundedThreadingMixIn, socketserver.UDPServer):
    address_family = socket.AF_INET


class _TCPServerV4(BoundedThreadingMixIn, socketserver.TCPServer):
    address_family = socket.AF_INET
    allow_reuse_address = True


class _V6OnlyMixIn:
    def server_bind(self):
        try:
            self.socket.setsockopt(
                socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        except OSError:
            pass
        super().server_bind()


class _UDPServerV6(_V6OnlyMixIn, BoundedThreadingMixIn,
                   socketserver.UDPServer):
    address_family = socket.AF_INET6


class _TCPServerV6(_V6OnlyMixIn, BoundedThreadingMixIn,
                   socketserver.TCPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = True


# ---------------------------------------------------------------- guardian

class Guardian:
    def __init__(self, config, base_dir, dispatcher=None):
        self.config = config
        self.base_dir = base_dir
        rcfg = config.get("resolver", {})
        self.bind = rcfg.get("bind", "0.0.0.0")
        self.bind_ipv6 = rcfg.get("bind_ipv6", "::")
        self.port = int(rcfg.get("port", 53))
        self.max_workers = int(rcfg.get("max_workers", 64))
        self.upstream = rcfg.get("upstream_dns", "9.9.9.9")
        self.upstream_port = int(rcfg.get("upstream_port", 53))
        # DNS runs over both UDP and TCP (RFC 7766 makes TCP support
        # mandatory for resolvers); the upstream transport is the
        # household's choice: "udp", "tcp", or "dot" (DNS over TLS,
        # encrypted — the installer asks this question aloud; see
        # install.py and DEPLOY.md).
        self.upstream_transport = rcfg.get("upstream_transport", "udp")
        self.upstream_tcp_port = int(
            rcfg.get("upstream_tcp_port", self.upstream_port))
        self.dot_port = int(rcfg.get("upstream_dot_port", 853))
        self.dot_hostname = rcfg.get("upstream_dot_hostname", "")
        self.dot_cafile = rcfg.get("upstream_dot_cafile", "") or None
        self.dnssec_mode = rcfg.get("dnssec", "off")
        if rcfg.get("cache_enabled", True):
            self.cache = ResponseCache(
                rcfg.get("cache_max_entries", 10000))
        else:
            self.cache = None
        self.block_response = rcfg.get("block_response", "zero")
        self.safesearch_enabled = bool(
            config.get("safesearch", {}).get("enabled", False))
        self.retention_days = float(
            config.get("retention", {}).get("detail_days", 56))
        profile_name = config.get("profile", {}).get("name", "family")
        self.profile = PROFILES.get(profile_name, PROFILES["family"])
        self.probe_domain = config.get("watchdog", {}).get(
            "probe_domain", "home.dome").lower()
        data_dir = os.path.join(
            base_dir, config.get("paths", {}).get("data_dir", "data"))
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        self.policy = Policy(os.path.join(base_dir, "blocklists"),
                             os.path.join(base_dir, "lists"))
        self.state = State(os.path.join(data_dir, "home_dome.db"))
        self.state.seed_devices(config.get("devices", {}).get("known", []))
        if dispatcher is None:
            from alerts import AlertDispatcher
            dispatcher = AlertDispatcher(config.get("alerts", {}), data_dir)
        self.alerts = dispatcher
        if self.policy.load_errors:
            self.alerts.fire(
                "list-problem", "lists",
                "The bundled blocking lists failed their integrity "
                "check and were not loaded: "
                + "; ".join(self.policy.load_errors)
                + ". The guardian is running on the household's own "
                  "lists only, which are much smaller. Run "
                  "'python3 lists.py status' and 'python3 lists.py "
                  "rollback' (or import a fresh bundle) to fix this.",
                severity="high")
        self._servers = []
        self._threads = []
        self._stopped = threading.Event()
        self.ipv6_active = False
        self._last_prune = 0.0
        self._maybe_prune(force=True)

    # -- housekeeping ----------------------------------------------------
    def _maybe_prune(self, force=False):
        """Expire old detail rows into weekly aggregates (retention.py).

        Pruning must never take the guardian down, so every failure
        is swallowed here; the watchdog's disk check is the backstop
        that speaks up if the diary ever does threaten the disk.
        """
        now = time.time()
        if not force and now - self._last_prune < 6 * 3600:
            return
        self._last_prune = now
        try:
            import retention
            retention.prune_database(
                os.path.join(self.data_dir, "home_dome.db"),
                self.retention_days)
        except Exception:
            pass

    # -- core decision, shared by the server and the self-test ---------
    def handle_query(self, data, client_ip):
        """Answer one DNS question. Never raises.

        The armour is deliberate: a malformed packet, a dead
        upstream, a full disk — none of them may kill the guardian
        or even the thread that carried the question. The
        self-test fuzzes this path with garbage to prove it.
        """
        try:
            return self._handle_query(data, client_ip)
        except Exception:
            try:
                parsed = parse_question(data)
                if parsed is not None:
                    return build_servfail(parsed[0], data[12:parsed[4]])
            except Exception:
                pass
            return None

    def _handle_query(self, data, client_ip):
        parsed = parse_question(data)
        if parsed is None:
            return None
        txid, domain, qtype, qclass, qend = parsed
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

        # The household's allowlist beats every list, including the
        # bundled snapshot and the SafeSearch signposts.
        if self.policy.allowed(domain):
            return self._answer_allowed(data, txid, question_wire,
                                        client_ip, domain, qtype,
                                        qclass, qtype_name)

        categories = list(self.profile["all"])
        if device and device["kid"]:
            categories += self.profile["kid_extra"]
        category = self.policy.match(domain, categories)
        if category:
            self.state.log_query(client_ip, domain, qtype_name,
                                 "blocked", category)
            return build_response(txid, question_wire, qtype,
                                  self.block_response)

        # SafeSearch signposts, for children's devices only, and
        # only when the household turned the feature on.
        if (self.safesearch_enabled and device and device["kid"]
                and qtype in (1, 28)
                and domain in SAFESEARCH_TARGETS):
            self.state.log_query(client_ip, domain, qtype_name,
                                 "safesearch", None)
            return build_cname_response(
                txid, question_wire, SAFESEARCH_TARGETS[domain])

        return self._answer_allowed(data, txid, question_wire,
                                    client_ip, domain, qtype, qclass,
                                    qtype_name)

    def _answer_allowed(self, data, txid, question_wire, client_ip,
                        domain, qtype, qclass, qtype_name):
        key = (domain, qtype, qclass)
        response = self.cache.get(key, txid) if self.cache else None
        if response is None:
            outbound = data
            if self.dnssec_mode == "upstream-ad":
                outbound = request_validation(data)
            response = self._forward(outbound, txid, question_wire)
            if self.cache is not None and response is not None:
                self.cache.put(key, response)
        self.state.log_query(client_ip, domain, qtype_name,
                             "allowed", None)
        return response

    # -- upstream ---------------------------------------------------------
    def _upstream_family(self):
        return socket.AF_INET6 if ":" in self.upstream \
            else socket.AF_INET

    def _forward(self, data, txid, question_wire):
        if self.upstream_transport == "tcp":
            return self._forward_tcp(data, txid, question_wire)
        if self.upstream_transport == "dot":
            return self._forward_dot(data, txid, question_wire)
        sock = socket.socket(self._upstream_family(),
                             socket.SOCK_DGRAM)
        try:
            sock.settimeout(5.0)
            sock.sendto(data, (self.upstream, self.upstream_port))
            response, _ = sock.recvfrom(65535)
            return response
        except OSError:
            return build_servfail(txid, question_wire)
        finally:
            sock.close()

    @staticmethod
    def _read_tcp_message(sock, txid, question_wire):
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

    def _forward_tcp(self, data, txid, question_wire):
        try:
            sock = socket.create_connection(
                (self.upstream, self.upstream_tcp_port), timeout=5.0)
        except OSError:
            return build_servfail(txid, question_wire)
        try:
            sock.sendall(struct.pack(">H", len(data)) + data)
            return self._read_tcp_message(sock, txid, question_wire)
        except OSError:
            return build_servfail(txid, question_wire)
        finally:
            sock.close()

    def _forward_dot(self, data, txid, question_wire):
        """DNS over TLS: the same question, inside an encrypted pipe.

        Whoever runs the upstream still sees the names — that is
        how DNS works, and the installer says so when the household
        chooses — but nobody between the house and the upstream
        can read them on the way, and nobody can tamper with the
        answers.
        """
        try:
            context = ssl.create_default_context(
                cafile=self.dot_cafile)
            raw = socket.create_connection(
                (self.upstream, self.dot_port), timeout=5.0)
        except (OSError, ssl.SSLError):
            return build_servfail(txid, question_wire)
        try:
            with context.wrap_socket(
                    raw, server_hostname=self.dot_hostname
                    or self.upstream) as tls:
                tls.sendall(struct.pack(">H", len(data)) + data)
                return self._read_tcp_message(tls, txid, question_wire)
        except (OSError, ssl.SSLError):
            return build_servfail(txid, question_wire)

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
                # A stalled client must not hold a bounded worker.
                self.request.settimeout(60)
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

        sem = threading.BoundedSemaphore(self.max_workers)
        servers = []

        def _serve(cls, address):
            server = cls(address, UDPHandler if "UDP" in cls.__name__
                         else TCPHandler)
            server._sem = sem
            thread = threading.Thread(
                target=server.serve_forever,
                kwargs={"poll_interval": 0.1}, daemon=True)
            thread.start()
            self._threads.append(thread)
            servers.append(server)
            return server

        _serve(_UDPServerV4, (self.bind, self.port))
        _serve(_TCPServerV4, (self.bind, self.port))
        if self.bind_ipv6:
            try:
                _serve(_UDPServerV6, (self.bind_ipv6, self.port))
                _serve(_TCPServerV6, (self.bind_ipv6, self.port))
                self.ipv6_active = True
            except OSError:
                self.ipv6_active = False
                self.alerts.fire(
                    "ipv6-unavailable", "guardian",
                    "The guardian could not listen on IPv6 on this "
                    "machine, so it is answering on IPv4 only. If "
                    "your devices can ask other resolvers over IPv6, "
                    "those questions are not covered; DEPLOY.md "
                    "explains the router settings that close this.",
                    severity="medium")
        self._servers = servers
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
            self._maybe_prune()
            self._stopped.wait(interval)

    def stop(self):
        self._stopped.set()
        for server in self._servers:
            server.shutdown()
            server.server_close()
        self._servers = []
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
          f"(upstream {guardian.upstream} via "
          f"{guardian.upstream_transport}). Ctrl-C to stop.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        guardian.stop()


if __name__ == "__main__":
    main()
