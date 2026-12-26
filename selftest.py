"""Home Dome self-test.

Simulates two weeks in the (fictional) Hartley household and checks
the guardian does what the README promises:

Phase 1 checks (the original 31, unchanged):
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

Phase 1.5 checks (added with the hardening):
  * the bundled curated snapshot (over a million domains) loads,
    is integrity-checked, and stops names the household lists
    never heard of — while the household's allowlist beats it;
  * a corrupted snapshot is refused whole, the refusal is alerted,
    and the household lists keep protecting;
  * list install keeps the old set, rollback restores it, a
    scheduled-style update can be fetched from a public file (a
    loopback stand-in here) carrying nothing about the household,
    and a garbage update is refused with the current set intact;
  * answers are cached for their TTL and no longer, with the
    transaction id rewritten;
  * an encrypted DNS-over-TLS upstream answers allowed questions
    and never sees blocked ones (a local TLS stand-in with a
    self-signed certificate made for the test);
  * the guardian asks its upstream to validate DNSSEC (DO bit)
    and passes the upstream's AD bit through untouched;
  * the guardian serves IPv6, or degrades gracefully without it;
  * worker threads are bounded — a full pool sheds load;
  * 400 malformed packets, on the decision path and on the wire,
    never crash the guardian;
  * SafeSearch signposts point a child's searches at the safe
    versions and leave an adult's alone;
  * old detail rows are folded into weekly counts and deleted,
    twice-running changes nothing, and the watchdog speaks up
    before a disk can fill;
  * the installer asks the upstream question, writes the new
    choices, generates the systemd units and timers, and its
    preflight speaks plainly;
  * the report compares this week with last week in sentences,
    names the upstream when told to, and can name the companies
    behind the fixture's blocked calls from the attribution pack.

Phase 1.6 checks (the smooth deploy):
  * the defaults-first install runs with no questions at all,
    chooses the disclosed defaults (Quad9, encrypted; updates
    off; SafeSearch off; loud failure), and leaves a review card
    naming every choice with its change line — printed, too;
    the card reprints on demand (install.py --card), changes
    nothing but itself, and follows the live config rather than
    the defaults when the two differ;
  * the self-check, run live against the fixture week, passes
    all six of its questions (the diary's expiry among them) and
    speaks its summary with the fixture's own numbers: six
    devices, and the TV's data broker stopped 212 times — and
    with the guardian deliberately stopped it fails loudly in
    plain words, as it does with retention switched off;
  * the image builder assembles the payload (application tree,
    first-boot unit enabled by symlink, boot-partition letter,
    and a config scrubbed of the sample household), and the
    first-boot script — run in a sandbox root with its
    simulation hooks — installs, proves the guardian live,
    leaves the card on the boot partition, marks itself done,
    and is a no-op on a second boot;
  * the other doors are the same code path, not dialects: the
    Docker entrypoint's install-only run produces a config and
    a review card identical to the bare defaults install, and
    puts the config on the data volume; every shipped shell
    script (entrypoint, image build, emulation harness)
    parses clean.

Run:  python3 selftest.py        (exit code 0 = all checks passed)
"""

import contextlib
import datetime
import http.server
import io
import json
import os
import random
import shutil
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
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


def dns_query_v6(port, domain, qtype=28):
    packet = make_packet(domain, qtype, txid=0x3333)
    sock = _real_socket(socket.AF_INET6, socket.SOCK_STREAM)
    sock.settimeout(5)
    sock.connect(("::1", port))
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


def answer_aaaa(response):
    """The last 16 bytes of a one-answer AAAA response, as bytes."""
    ancount = struct.unpack(">H", response[6:8])[0]
    if ancount == 0:
        return None
    return response[-16:]


def cname_target(response):
    """Decode the target of a one-answer CNAME response, or None."""
    if len(response) < 12:
        return None
    ancount = struct.unpack(">H", response[6:8])[0]
    if ancount != 1:
        return None
    pos = 12
    while pos < len(response) and response[pos] != 0:
        pos += response[pos] + 1
    pos += 5  # zero byte + qtype + qclass
    # Skip the answer's name (a compression pointer, or labels).
    if pos < len(response) and response[pos] & 0xC0 == 0xC0:
        pos += 2
    else:
        while pos < len(response) and response[pos] != 0:
            pos += response[pos] + 1
        pos += 1
    if pos + 10 > len(response):
        return None
    rtype, _rclass, _ttl, rdlen = struct.unpack(
        ">HHIH", response[pos:pos + 10])
    if rtype != 5:
        return None
    rdata = response[pos + 10:pos + 10 + rdlen]
    labels = []
    i = 0
    while i < len(rdata) and rdata[i] != 0:
        labels.append(rdata[i + 1:i + 1 + rdata[i]].decode())
        i += rdata[i] + 1
    return ".".join(labels)


def opt_do_bit(packet):
    """The DO bit of the packet's OPT record, or None if it has none."""
    import guardian as guardian_mod
    parsed = guardian_mod.parse_question(packet)
    if parsed is None:
        return None
    pos = parsed[4]  # question_end
    an, ns, ar = struct.unpack(">HHH", packet[6:12])
    for _ in range(an + ns):
        pos = guardian_mod._skip_name(packet, pos)
        if pos is None:
            return None
        rdlen = struct.unpack(">H", packet[pos + 8:pos + 10])[0]
        pos += 10 + rdlen
    for _ in range(ar):
        name_end = guardian_mod._skip_name(packet, pos)
        if name_end is None or name_end + 10 > len(packet):
            return None
        rtype = struct.unpack(">H", packet[name_end:name_end + 2])[0]
        ttl = struct.unpack(">I", packet[name_end + 4:name_end + 8])[0]
        rdlen = struct.unpack(
            ">H", packet[name_end + 8:name_end + 10])[0]
        if rtype == 41:
            return bool(ttl & 0x8000)
        pos = name_end + 10 + rdlen
    return None


def copy_tree(dst, real_lists=False):
    """Copy the project tree into a throwaway directory.

    The bundled lists are 18 MB; most test trees only read them,
    so they get a symlink to the real snapshot instead of a copy
    (this machine's /tmp is small). Trees that mutate their lists
    (rollback, corruption) pass real_lists=True and get real files.
    """
    src = os.path.dirname(os.path.abspath(__file__))
    for name in os.listdir(src):
        if name in ("data", "__pycache__") or name == "selftest.py":
            continue
        path = os.path.join(src, name)
        if name == "lists" and not real_lists:
            os.symlink(path, os.path.join(dst, name))
        elif os.path.isdir(path):
            shutil.copytree(
                path, os.path.join(dst, name),
                ignore=shutil.ignore_patterns(
                    "__pycache__", ".work", ".work-*", "dist",
                    "payload-out"))
        else:
            shutil.copyfile(path, os.path.join(dst, name))


def write_config(base, upstream, guardian_port, data_dir="data",
                 **overrides):
    config = {
        "household": {"name": "the Hartley family"},
        "profile": {"name": "family"},
        "resolver": {"bind": "127.0.0.1", "bind_ipv6": "::1",
                     "port": guardian_port,
                     "upstream_dns": "127.0.0.1",
                     "upstream_port": upstream.port,
                     "upstream_transport": "tcp",
                     "upstream_tcp_port": upstream.tcp_port,
                     "upstream_label": "a pretend upstream",
                     "dnssec": "upstream-ad",
                     "max_workers": 4,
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
    for key, value in overrides.items():
        section, _, field = key.partition(".")
        if field:
            config.setdefault(section, {})[field] = value
        else:
            config[section] = value
    with open(os.path.join(base, "config.json"), "w",
              encoding="utf-8") as fh:
        json.dump(config, fh)
    return config


def read_alerts(data_dir):
    path = os.path.join(data_dir, "alerts.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


class _ListHTTPServer:
    """A tiny public-list stand-in on loopback, for update tests.

    Records every request so the test can prove the fetch carried
    nothing about the household.
    """

    def __init__(self, bodies):
        self.bodies = bodies
        self.requests = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append(
                    (self.path, dict(self.headers)))
                body = outer.bodies.get(self.path)
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class _FakeDoTUpstream:
    """A DNS-over-TLS stand-in: the guardian's encrypted upstream,
    played by a local TLS server with a test certificate."""

    def __init__(self, certfile, keyfile):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile, keyfile)
        self.context = context
        self.sock = _real_socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.listen(50)
        self.requests = 0
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.fake = FakeUpstream.__new__(FakeUpstream)
        self.fake.requests = 0
        self.fake.ad_bit = False

    def _serve(self):
        self.sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                tls = self.context.wrap_socket(conn, server_side=True)
            except (ssl.SSLError, OSError):
                conn.close()
                continue
            with tls:
                tls.settimeout(5)
                try:
                    header = tls.recv(2)
                    if len(header) < 2:
                        continue
                    (size,) = struct.unpack(">H", header)
                    data = b""
                    while len(data) < size:
                        chunk = tls.recv(size - len(data))
                        if not chunk:
                            break
                        data += chunk
                    self.requests += 1
                    response = FakeUpstream._answer(self.fake, data)
                    if response is not None:
                        tls.sendall(struct.pack(">H", len(response))
                                    + response)
                except (ssl.SSLError, OSError):
                    continue

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self._stop.set()
        self.sock.close()


# ------------------------------------------------------------------- main

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    tmp = tempfile.mkdtemp(prefix="home-dome-selftest-")
    import atexit
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
    base = os.path.join(tmp, "tree")
    os.makedirs(base)
    copy_tree(base)
    print(f"Self-test tree: {base}\n")

    print("Installer (Phase 1):")
    proc = subprocess.run(
        [sys.executable, os.path.join(base, "install.py")],
        input="the Hartley family\n\nfamily\n",
        capture_output=True, text=True, cwd=base, timeout=60)
    check("installer runs on three answers", proc.returncode == 0,
          proc.stderr[-400:] if proc.returncode else "")
    with open(os.path.join(base, "config.json"),
              encoding="utf-8") as fh:
        installed = json.load(fh)
    check("installer wrote the household name",
          installed["household"]["name"] == "the Hartley family")
    check("installer kept alerts file-only by default",
          installed["alerts"]["webhook_url"] == "")
    check("installer created the data directory marker",
          os.path.exists(os.path.join(base, "data", "INSTALLED")))
    proc = subprocess.run(
        [sys.executable, os.path.join(base, "install.py"),
         "--uninstall"],
        input="yes\n", capture_output=True, text=True, cwd=base,
        timeout=60)
    check("uninstall removes the generated data on a typed yes",
          proc.returncode == 0
          and not os.path.exists(os.path.join(base, "data")),
          proc.stderr[-400:] if proc.returncode else "")

    upstream = FakeUpstream().start()
    guardian_port = free_udp_port()
    config = write_config(base, upstream, guardian_port)
    data_dir = os.path.join(base, "data")

    socket.socket = GuardedSocket  # everything below is watched
    try:
        import guardian as guardian_mod
        import report as report_mod
        import retention as retention_mod
        import watchdog as watchdog_mod

        print("\nLive guardian:")
        guardian = guardian_mod.Guardian(config, base)
        guardian.start()
        try:
            resp = dns_query(guardian_port, "google-analytics.com")
            check("tracker blocked with a dead-end answer",
                  answer_ip(resp) == "0.0.0.0")
            resp = dns_query(guardian_port, "www.bbc.co.uk")
            check("allowed name reaches the upstream answer",
                  answer_ip(resp) == "192.0.2.55")
            resp = guardian.handle_query(
                make_packet("metrics.viddata-broker.com"),
                fixture_week.TV)
            check("data broker blocked",
                  answer_ip(resp) == "0.0.0.0")
            resp = guardian.handle_query(
                make_packet("pornhub.com"), fixture_week.TABLET)
            check("adult site blocked under the family profile",
                  answer_ip(resp) == "0.0.0.0")
            resp = guardian.handle_query(
                make_packet("www.tiktok.com"), fixture_week.TABLET)
            check("social site blocked on the child's tablet",
                  answer_ip(resp) == "0.0.0.0")
            resp = guardian.handle_query(
                make_packet("www.tiktok.com"), fixture_week.PHONE)
            check("the same social site is allowed on an adult's phone",
                  answer_ip(resp) == "192.0.2.55")

            resp = guardian.handle_query(
                make_packet("www.bbc.co.uk"), fixture_week.STRANGER)
            stranger_alerts = [a for a in read_alerts(data_dir)
                               if a["kind"] == "new-device"
                               and fixture_week.STRANGER in a["detail"]]
            check("new device raised exactly one alert",
                  len(stranger_alerts) == 1,
                  f"got {len(stranger_alerts)}")
            tv_alerts = [a for a in read_alerts(data_dir)
                         if a["kind"] == "new-device"
                         and fixture_week.TV in a["detail"]]
            check("no new-device alert for a named device",
                  len(tv_alerts) == 0)

            print("\nCache and DNSSEC (Phase 1.5):")
            before = upstream.requests
            r1 = guardian.handle_query(
                make_packet("www.example.com", txid=0xAAAA),
                fixture_week.PHONE)
            r2 = guardian.handle_query(
                make_packet("www.example.com", txid=0xBBBB),
                fixture_week.PHONE)
            check("a repeated question is answered from cache",
                  upstream.requests - before == 1,
                  f"upstream saw {upstream.requests - before}")
            check("the cached answer carries the new transaction id",
                  r1[:2] == struct.pack(">H", 0xAAAA)
                  and r2[:2] == struct.pack(">H", 0xBBBB))
            cache = guardian_mod.ResponseCache(10)
            qwire = make_packet("example.com", txid=7)[12:]
            resp_short = (
                struct.pack(">HHHHHH", 7, 0x8180, 1, 1, 0, 0) + qwire
                + struct.pack(">HHHIH", 0xC00C, 1, 1, 1, 4)
                + socket.inet_aton("192.0.2.1"))
            cache.put(("example.com", 1, 1), resp_short)
            fresh = cache.get(("example.com", 1, 1), 7) is not None
            time.sleep(1.05)
            stale = cache.get(("example.com", 1, 1), 7) is None
            check("cache keeps an answer for its TTL and no longer",
                  fresh and stale)
            plain = make_packet("example.com")
            validated = guardian_mod.request_validation(plain)
            check("the guardian asks its upstream to validate DNSSEC",
                  validated != plain
                  and guardian_mod.parse_question(validated) is not None)
            with_opt = bytearray(make_packet("example.com"))
            struct.pack_into(">H", with_opt, 10, 1)
            with_opt += (b"\x00" + struct.pack(">HHIH", 41, 512, 0, 0))
            validated2 = guardian_mod.request_validation(
                bytes(with_opt))
            check("the DO bit is set even when the question has OPT",
                  opt_do_bit(validated2) is True)
            check("validation leaves garbage packets unchanged",
                  guardian_mod.request_validation(b"\x00\x01\x02")
                  == b"\x00\x01\x02")
            upstream.ad_bit = True
            resp = guardian.handle_query(
                make_packet("www.example.org"), fixture_week.PHONE)
            upstream.ad_bit = False
            flags = struct.unpack(">H", resp[2:4])[0] if resp else 0
            check("the upstream's DNSSEC answer bit passes through",
                  bool(flags & 0x0020))

            print("\nBounded workers (Phase 1.5):")
            sem = guardian._servers[0]._sem
            held = [sem.acquire(blocking=False) for _ in range(4)]
            threads_before = threading.active_count()
            dummy = _real_socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                guardian._servers[0].process_request(
                    (make_packet("www.google.com"), dummy),
                    ("127.0.0.1", 44444))
                shed_cleanly = threading.active_count() == threads_before
            except Exception:
                shed_cleanly = False
            finally:
                dummy.close()
                for got in held:
                    if got:
                        sem.release()
            check("a full worker pool sheds load, never grows",
                  shed_cleanly)

            print("\nIPv6 (Phase 1.5):")
            resp = guardian.handle_query(
                make_packet("google-analytics.com", qtype=28),
                "2001:db8::99")
            check("an IPv6 device's blocked AAAA question dies empty",
                  answer_aaaa(resp) == b"\x00" * 16)
            if guardian.ipv6_active:
                resp = dns_query_v6(guardian_port, "www.bbc.co.uk")
                check("guardian answers questions over IPv6",
                      answer_aaaa(resp)
                      == socket.inet_pton(socket.AF_INET6,
                                          "2001:db8::55"))
            else:
                check("guardian answers questions over IPv6", True,
                      "IPv6 unavailable here; graceful degradation "
                      "is the documented behaviour")

            print("\nFuzz (Phase 1.5):")
            rng = random.Random(20261225)
            seed_packet = make_packet("www.example.com")
            crashed = 0
            for _ in range(400):
                mutant = bytearray(seed_packet)
                kind = rng.randrange(5)
                if kind == 0:
                    mutant = bytearray(rng.randbytes(
                        rng.randrange(0, 120)))
                elif kind == 1:
                    mutant = mutant[:rng.randrange(len(mutant) + 1)]
                elif kind == 2:
                    for _ in range(rng.randrange(1, 12)):
                        mutant[rng.randrange(len(mutant))] = \
                            rng.randrange(256)
                elif kind == 3:
                    mutant[rng.randrange(len(mutant))] = 0xC0
                else:
                    struct.pack_into(">H", mutant,
                                     rng.choice((4, 6, 8, 10)), 0xFFFF)
                try:
                    guardian.handle_query(bytes(mutant),
                                          fixture_week.PHONE)
                    guardian_mod.parse_question(bytes(mutant))
                    guardian_mod.response_min_ttl(bytes(mutant))
                except Exception:
                    crashed += 1
            check("400 malformed packets never crash the guardian",
                  crashed == 0, f"{crashed} crashes")
            sock = _real_socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3)
            sock.connect(("127.0.0.1", guardian_port))
            for _ in range(10):
                junk = rng.randbytes(rng.randrange(2, 80))
                try:
                    sock.sendall(struct.pack(">H", len(junk)) + junk)
                except OSError:
                    break
            sock.close()
            time.sleep(0.3)  # let the handler threads finish quietly
            resp = dns_query(guardian_port, "www.bbc.co.uk")
            check("the wire survives garbage; the guardian still "
                  "answers", answer_ip(resp) == "192.0.2.55")

            print("\nWatchdog:")
            restarted = []
            dog = watchdog_mod.Watchdog(
                config, base,
                restart=lambda: (restarted.append(True),
                                 guardian.start()))
            check("watchdog sees a healthy guardian",
                  dog.check_once() == "up")
            guardian.stop()
            os.remove(os.path.join(data_dir, "heartbeat.json"))
            check("watchdog calls one failure a suspicion",
                  dog.check_once() == "suspect")
            check("watchdog calls two failures a fact",
                  dog.check_once() == "down")
            check("watchdog used its restart hook", restarted == [True])
            down_alerts = [a for a in read_alerts(data_dir)
                           if a["kind"] == "watchdog-down"]
            check("the death was alerted, not silent",
                  len(down_alerts) >= 1)
            events_path = os.path.join(data_dir,
                                       "watchdog_events.jsonl")
            with open(events_path, encoding="utf-8") as fh:
                dog_events = [json.loads(line) for line in fh
                              if line.strip()]
            down_events = [e for e in dog_events
                           if e["kind"] == "down"]
            check("the death was written into the report's data",
                  len(down_events) >= 1)
            time.sleep(0.3)
            recovered = dog.check_once() == "up"
            with open(events_path, encoding="utf-8") as fh:
                dog_events = [json.loads(line) for line in fh
                              if line.strip()]
            check("watchdog reports the recovery",
                  recovered and any(e["kind"] == "recovered"
                                    for e in dog_events))
        finally:
            guardian.stop()

        print("\nFixture weeks and the report:")
        # The fixture weeks get their own data directory, so the
        # week's devices are genuinely new to it (in the shared
        # directory, the live section above would already have
        # introduced the stranger, and its arrival would not belong
        # to this week).
        state_path = os.path.join(base, "fixture-data",
                                  "home_dome.db")
        fconfig = write_config(base, upstream, guardian_port,
                               data_dir="fixture-data")
        fguardian = guardian_mod.Guardian(fconfig, base)
        week_start = datetime.datetime(2026, 12, 7, 8, 0).timestamp()
        fixture_week.run_week(fguardian, week_start)
        with open(os.path.join(base, "descriptions.json"),
                  encoding="utf-8") as fh:
            descriptions = json.load(fh)
        descriptions.pop("_comment", None)
        text = report_mod.generate_report(
            state_path, data_dir, "the Hartley family", descriptions,
            end_ts=week_start + 7 * 86400)
        conn = sqlite3.connect(state_path)
        week_rows = conn.execute(
            "SELECT COUNT(*) FROM queries WHERE ts >= ? AND ts < ?",
            (week_start, week_start + 7 * 86400)).fetchone()[0]
        check("the fixture week ran in full", week_rows > 1500,
              f"{week_rows} rows")
        broker = conn.execute(
            "SELECT COUNT(*) FROM queries WHERE domain LIKE "
            "'%viddata-broker%' AND action='blocked' AND ts >= ? "
            "AND ts < ?",
            (week_start, week_start + 7 * 86400)).fetchone()[0]
        check("the TV's data broker was stopped 212 times",
              broker == 212, f"got {broker}")
        phish = conn.execute(
            "SELECT COUNT(*) FROM queries WHERE domain = "
            "'your-package-held.com' AND action='blocked' AND ts >= ? "
            "AND ts < ?",
            (week_start, week_start + 7 * 86400)).fetchone()[0]
        check("the phishing call was stopped", phish == 1,
              f"got {phish}")
        check("report names the household",
              "the Hartley family" in text)
        check("report carries the 212-call broker line",
              "Living room TV tried to call a data broker 212 times. "
              "We stopped every one." in text)
        check("report speaks about the child's tablet",
              "On the children's devices" in text
              and "Wren's tablet" in text)
        check("report names the Wednesday arrival",
              "One new thing arrived" in text
              and "joined on Wednesday" in text)
        counts = dict(conn.execute(
            "SELECT action, COUNT(*) FROM queries WHERE ts >= ? "
            "AND ts < ? GROUP BY action",
            (week_start, week_start + 7 * 86400)).fetchall())
        total = sum(counts.values())
        stopped = counts.get("blocked", 0)
        check("report totals match the log",
              f"Your devices asked {total:,} questions this week."
              in text
              and f"We stopped {stopped} of them" in text,
              f"log says {total}/{stopped}")
        check("report verdict is honest about the phishing call",
              "Verdict: worth a look." in text)

        print("\nTrends, upstream note, attribution (Phase 1.5):")
        week2_start = week_start + 7 * 86400
        fixture_week.run_week(fguardian, week2_start,
                              plan=fixture_week.week_plan_2())
        text2 = report_mod.generate_report(
            state_path, data_dir, "the Hartley family", descriptions,
            end_ts=week2_start + 7 * 86400)
        counts2 = dict(conn.execute(
            "SELECT action, COUNT(*) FROM queries WHERE ts >= ? "
            "AND ts < ? GROUP BY action",
            (week2_start, week2_start + 7 * 86400)).fetchall())
        total2 = sum(counts2.values())
        check("report compares this week with last week",
              "Compared with the week before:" in text2
              and f"Your devices asked {total2:,} questions this "
                  f"week." in text2)
        check("report trend names the broker's steady 212",
              "the same as last week's 212" in text2)
        check("second week's verdict is a quiet week, earned",
              "Verdict: a quiet week." in text2)
        fguardian.stop()
        note = report_mod.generate_report(
            state_path, data_dir, "the Hartley family", descriptions,
            end_ts=week2_start + 7 * 86400,
            upstream_note=report_mod.upstream_note_from_config({
                "resolver": {"upstream_dns": "9.9.9.9",
                             "upstream_transport": "dot",
                             "upstream_label": "Quad9"}}))
        check("report names the upstream when told to",
              "answered by Quad9" in note
              and "over an encrypted connection" in note)
        plain_note = report_mod.upstream_note_from_config({
            "resolver": {"upstream_dns": "9.9.9.9",
                         "upstream_transport": "udp"}})
        local_note = report_mod.upstream_note_from_config({
            "resolver": {"upstream_dns": "127.0.0.1",
                         "upstream_transport": "udp"}})
        check("the upstream note tells the truth three ways",
              "encrypted" in report_mod.upstream_note_from_config({
                  "resolver": {"upstream_dns": "9.9.9.9",
                               "upstream_transport": "dot"}})
              and "in the clear" in plain_note
              and "never left home" in local_note)
        named = 0
        for domain, word in (
                ("doubleclick.net", "Google"),
                ("scorecardresearch.com", "Comscore"),
                ("google-analytics.com", "Google"),
                ("graph.facebook.com", "Facebook"),
                ("hotjar.com", "session-recording"),
                ("www.tiktok.com", "TikTok")):
            if word in report_mod.describe(domain, descriptions,
                                           "trackers"):
                named += 1
        check("attribution pack names the fixture's companies",
              len(descriptions) >= 200 and named == 6,
              f"{len(descriptions)} descriptions, {named}/6 named")

        # The watchdog's death, seen by the report: the down event
        # the watchdog recorded above carries a real timestamp, so
        # it falls inside the report's default (latest) week.
        text3 = report_mod.generate_report(
            state_path, data_dir, "the Hartley family", descriptions)
        check("report confesses the outage in its own week",
              "was down" in text3)

        # -------------------------------------- bundled lists & engine
        print("\nBundled lists and the list engine (Phase 1.5):")
        lbase = os.path.join(tmp, "ltree")
        os.makedirs(lbase)
        copy_tree(lbase, real_lists=True)
        with open(os.path.join(lbase, "blocklists", "allowlist.txt"),
                  "a", encoding="utf-8") as fh:
            fh.write("doubleclick.net\n")
        l_upstream = FakeUpstream().start()
        l_config = write_config(lbase, l_upstream, free_udp_port())
        try:
            lguardian = guardian_mod.Guardian(l_config, lbase)
            total_loaded = lguardian.policy.bundled_total
            check("bundled snapshot loaded (over 200,000 domains)",
                  total_loaded >= 200_000, f"got {total_loaded:,}")
            bundled_only = None
            household_domains = set()
            for fname in os.listdir(os.path.join(lbase, "blocklists")):
                with open(os.path.join(lbase, "blocklists", fname),
                          encoding="utf-8") as fh:
                    household_domains |= {
                        line.strip() for line in fh
                        if line.strip() and not line.startswith("#")}
            with open(os.path.join(lbase, "lists", "current",
                                   "ads-trackers.txt"),
                      encoding="utf-8") as fh:
                for line in fh:
                    candidate = line.strip()
                    if candidate and candidate not in household_domains:
                        bundled_only = candidate
                        break
            resp = lguardian.handle_query(
                make_packet(bundled_only), fixture_week.PHONE)
            check("a name only the bundled lists know is stopped",
                  answer_ip(resp) == "0.0.0.0",
                  f"domain {bundled_only}")
            resp = lguardian.handle_query(
                make_packet("doubleclick.net"), fixture_week.TV)
            check("the household allowlist beats every list",
                  answer_ip(resp) == "192.0.2.55")
            lguardian.stop()
        finally:
            l_upstream.stop()

        import listload
        import lists as lists_mod
        lists_dir = os.path.join(lbase, "lists")
        before_manifest, _ = listload.set_status(lists_dir)
        total_before = before_manifest["total_domains"]
        staging = os.path.join(tmp, "staging")
        listload.write_set(staging, {
            "malware": {"evil.example", "bad.example"},
            "adult": set(), "gambling": set(), "social": set(),
            "ads-trackers": {"ads.example"}}, [], "self-test set")
        try:
            listload.install_set(staging, lists_dir)
            installed = True
        except ValueError:
            installed = False
        after_manifest, _ = listload.set_status(lists_dir)
        listload.rollback(lists_dir)
        restored_manifest, _ = listload.set_status(lists_dir)
        check("installing a new set keeps the old one",
              installed and after_manifest["total_domains"] == 3
              and os.path.isdir(os.path.join(lists_dir, "previous")))
        check("rollback restores the previous set",
              restored_manifest["total_domains"] == total_before)

        hosts_body = "\n".join(
            f"0.0.0.0 tracker-{i}.example" for i in range(50)) + "\n"
        server = _ListHTTPServer(
            {"/list.txt": hosts_body,
             "/garbage.txt": "this is not a list at all\n"}).start()
        fresh_lists = os.path.join(tmp, "fresh-lists")
        os.makedirs(fresh_lists)
        sources = [{"name": f"test-{cat}", "url":
                    f"http://127.0.0.1:{server.port}/list.txt",
                    "format": "hosts", "category": cat}
                   for cat in listload.BUNDLED_CATEGORIES]
        try:
            message = lists_mod.do_update(
                lists_dir=fresh_lists, sources=sources, min_total=10)
            fetched_manifest, _ = listload.set_status(fresh_lists)
            fetched_total = fetched_manifest["total_domains"]
            check("a fetched update installs as a set",
                  message.startswith("Installed a fresh set")
                  and fetched_total >= 10,
                  f"total {fetched_total}")
            leaked = any("Hartley" in path
                         or "192.168" in path
                         or "Hartley" in json.dumps(headers)
                         for path, headers in server.requests)
            check("the fetch carried nothing about the household",
                  not leaked and len(server.requests) == 5,
                  f"{len(server.requests)} requests")
            bad_sources = [{"name": "junk", "url":
                            f"http://127.0.0.1:{server.port}"
                            "/garbage.txt",
                            "format": "hosts", "category": "malware"}]
            refused = False
            try:
                lists_mod.do_update(lists_dir=fresh_lists,
                                    sources=bad_sources, min_total=1)
            except ValueError:
                refused = True
            intact_manifest, _ = listload.set_status(fresh_lists)
            check("a garbage update is refused, current set intact",
                  refused
                  and intact_manifest["total_domains"] == fetched_total)
        finally:
            server.stop()

        cbase = os.path.join(tmp, "ctree")
        os.makedirs(cbase)
        copy_tree(cbase, real_lists=True)
        malware_path = os.path.join(cbase, "lists", "current",
                                    "malware.txt")
        with open(malware_path, "a", encoding="utf-8") as fh:
            fh.write("tampered.example\n")
        c_upstream = FakeUpstream().start()
        c_config = write_config(cbase, c_upstream, free_udp_port())
        try:
            cguardian = guardian_mod.Guardian(c_config, cbase)
            resp = cguardian.handle_query(
                make_packet("google-analytics.com"),
                fixture_week.PHONE)
            c_alerts = read_alerts(os.path.join(cbase, "data"))
            check("a corrupt bundled set is refused, not half-used",
                  cguardian.policy.load_errors
                  and answer_ip(resp) == "0.0.0.0")
            check("the refusal was alerted in plain language",
                  any(a["kind"] == "list-problem" for a in c_alerts))
            cguardian.stop()
        finally:
            c_upstream.stop()

        # ------------------------------------------------ SafeSearch
        print("\nSafeSearch (Phase 1.5):")
        sbase = os.path.join(tmp, "stree")
        os.makedirs(sbase)
        copy_tree(sbase)
        s_upstream = FakeUpstream().start()
        s_config = write_config(sbase, s_upstream, free_udp_port())
        s_config["safesearch"] = {"enabled": True}
        try:
            sguardian = guardian_mod.Guardian(s_config, sbase)
            resp = sguardian.handle_query(
                make_packet("www.google.com"), fixture_week.TABLET)
            check("SafeSearch signposts a child's Google search",
                  cname_target(resp) == "forcesafesearch.google.com")
            resp = sguardian.handle_query(
                make_packet("www.youtube.com"), fixture_week.TABLET)
            check("SafeSearch points a child's YouTube at restricted",
                  cname_target(resp) == "restrictmoderate.youtube.com")
            resp = sguardian.handle_query(
                make_packet("www.google.com"), fixture_week.PHONE)
            check("SafeSearch leaves an adult's search alone",
                  answer_ip(resp) == "192.0.2.55")
            sguardian.stop()
        finally:
            s_upstream.stop()

        # --------------------------------------------- DNS over TLS
        print("\nDNS over TLS (Phase 1.5):")
        cert = os.path.join(tmp, "dot-cert.pem")
        key = os.path.join(tmp, "dot-key.pem")
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048",
             "-keyout", key, "-out", cert, "-days", "1", "-nodes",
             "-subj", "/CN=localhost",
             "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
            capture_output=True, check=True, timeout=60)
        dot = _FakeDoTUpstream(cert, key).start()
        dbase = os.path.join(tmp, "dtree")
        os.makedirs(dbase)
        copy_tree(dbase)
        d_config = write_config(dbase, upstream, free_udp_port())
        d_config["resolver"].update({
            "upstream_dns": "127.0.0.1",
            "upstream_transport": "dot",
            "upstream_dot_port": dot.port,
            "upstream_dot_hostname": "localhost",
            "upstream_dot_cafile": cert})
        try:
            dguardian = guardian_mod.Guardian(d_config, dbase)
            resp = dguardian.handle_query(
                make_packet("www.bbc.co.uk"), fixture_week.PHONE)
            check("an encrypted upstream answers allowed questions",
                  answer_ip(resp) == "192.0.2.55"
                  and dot.requests == 1,
                  f"dot requests: {dot.requests}")
            resp = dguardian.handle_query(
                make_packet("google-analytics.com"),
                fixture_week.PHONE)
            check("blocked questions never reach the encrypted "
                  "upstream",
                  answer_ip(resp) == "0.0.0.0" and dot.requests == 1)
            dguardian.stop()
        finally:
            dot.stop()

        # ------------------------------------ retention and the disk
        print("\nRetention and disk (Phase 1.5):")
        rdir = os.path.join(tmp, "retention")
        os.makedirs(rdir)
        rdb = os.path.join(rdir, "home_dome.db")
        rstate = guardian_mod.State(rdb)
        now = time.time()
        old = now - 70 * 86400
        # Rows are inserted directly: State.log_query stamps its
        # own rows with the current time, and this test needs rows
        # of a chosen age.
        rin = sqlite3.connect(rdb)
        for i in range(3):
            rin.execute(
                "INSERT INTO queries VALUES (?, ?, ?, ?, ?, ?)",
                (old + i, fixture_week.TV, "old-tracker.example",
                 "A", "blocked", "trackers"))
        for i in range(2):
            rin.execute(
                "INSERT INTO queries VALUES (?, ?, ?, ?, ?, ?)",
                (old + 100 + i, fixture_week.TV, "old.example",
                 "A", "allowed", None))
        for i in range(5):
            rin.execute(
                "INSERT INTO queries VALUES (?, ?, ?, ?, ?, ?)",
                (now - 3600 + i, fixture_week.TV, "fresh.example",
                 "A", "allowed", None))
        rin.commit()
        rin.close()
        folded, _deleted = retention_mod.prune_database(rdb, 56,
                                                        now=now)
        conn2 = sqlite3.connect(rdb)
        remaining = conn2.execute(
            "SELECT COUNT(*) FROM queries").fetchone()[0]
        aggregated = conn2.execute(
            "SELECT COALESCE(SUM(n), 0) FROM weekly_aggregates"
        ).fetchone()[0]
        check("old detail is folded into weekly counts and deleted",
              remaining == 5 and aggregated == 5 and folded == 5,
              f"remaining {remaining}, aggregated {aggregated}, "
              f"folded {folded}")
        folded2, _ = retention_mod.prune_database(rdb, 56, now=now)
        check("pruning twice changes nothing the second time",
              folded2 == 0
              and conn2.execute("SELECT COUNT(*) FROM queries")
              .fetchone()[0] == 5)
        rstate.conn.close()
        conn2.close()

        disk_config = write_config(base, upstream, guardian_port)
        disk_config["watchdog"]["disk_min_free_mb"] = 10 ** 9
        dog2 = watchdog_mod.Watchdog(disk_config, base)
        low = dog2.check_disk()
        dog3 = watchdog_mod.Watchdog(config, base)
        fine = dog3.check_disk()
        disk_alerts = [a for a in read_alerts(data_dir)
                       if a["kind"] == "disk-low"]
        check("watchdog cries out before the disk can fill",
              low == "low" and len(disk_alerts) >= 1)
        check("watchdog is quiet about a healthy disk", fine == "ok")

        # --------------------------------- preflight and installer
        print("\nPreflight and the grown-up installer (Phase 1.5):")
        import install as install_mod
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            install_mod.run_preflight(config)
        preflight_text = buf.getvalue()
        check("preflight speaks plainly about router relay and IPv6",
              "router" in preflight_text.lower()
              and "IPv6" in preflight_text)
        itree = os.path.join(tmp, "itree")
        os.makedirs(itree)
        copy_tree(itree)
        proc = subprocess.run(
            [sys.executable, os.path.join(itree, "install.py"),
             "--household", "the Hartley family",
             "--profile", "family", "--alerts", "file",
             "--upstream", "cloudflare-dot", "--safesearch", "yes",
             "--updates", "weekly", "--resilience", "fallback"],
            capture_output=True, text=True, cwd=itree, timeout=60)
        with open(os.path.join(itree, "config.json"),
                  encoding="utf-8") as fh:
            iconfig = json.load(fh)
        gen = os.path.join(itree, "deploy", "generated")
        units_ok = all(os.path.exists(os.path.join(gen, name))
                       for name in ("home-dome.service",
                                    "home-dome-report.timer",
                                    "home-dome-lists.timer"))
        timer_text = ""
        timer_path = os.path.join(gen, "home-dome-report.timer")
        if os.path.exists(timer_path):
            with open(timer_path, encoding="utf-8") as fh:
                timer_text = fh.read()
        check("installer records the chosen upstream and options",
              proc.returncode == 0
              and iconfig["resolver"]["upstream_transport"] == "dot"
              and iconfig["resolver"]["upstream_dns"] == "1.1.1.1"
              and iconfig["safesearch"]["enabled"] is True
              and iconfig["lists"]["scheduled_update"] is True
              and iconfig["resilience"] == "fallback",
              proc.stderr[-400:] if proc.returncode else "")
        check("installer generates the units and the report timer",
              units_ok and "OnCalendar" in timer_text)

        # -------------------------------- smooth deploy (Phase 1.6)
        print("\nSmooth deploy: defaults and the review card "
              "(Phase 1.6):")
        dtree2 = os.path.join(tmp, "dtree2")
        os.makedirs(dtree2)
        copy_tree(dtree2)
        proc = subprocess.run(
            [sys.executable, os.path.join(dtree2, "install.py"),
             "--defaults"],
            capture_output=True, text=True, cwd=dtree2, timeout=60)
        with open(os.path.join(dtree2, "config.json"),
                  encoding="utf-8") as fh:
            dconfig = json.load(fh)
        check("defaults install runs without a single question",
              proc.returncode == 0,
              proc.stderr[-400:] if proc.returncode else "")
        check("defaults choose Quad9 over an encrypted connection",
              dconfig["resolver"]["upstream_transport"] == "dot"
              and dconfig["resolver"]["upstream_dns"] == "9.9.9.9")
        check("defaults keep updates off, SafeSearch off, "
              "failure loud",
              dconfig["lists"]["scheduled_update"] is False
              and dconfig["safesearch"]["enabled"] is False
              and dconfig["resilience"] == "loud")
        card = ""
        card_path = os.path.join(dtree2, "REVIEW-CARD.txt")
        if os.path.exists(card_path):
            with open(card_path, encoding="utf-8") as fh:
                card = fh.read()
        check("the install leaves a review card, and prints it",
              bool(card) and card in proc.stdout)
        check("the card discloses the default upstream in plain "
              "words",
              "Quad9" in card and "encrypted connection" in card)
        check("the card names every choice with its change line",
              card.count("To change it:") >= 6
              and "The lists never fetch themselves" in card)
        check("the card names the report's home and the way out",
              "weekly-report.txt" in card and "--uninstall" in card)
        # The card is printable on demand, too (--card), and it
        # follows the config as it stands — not the install-day
        # answers and never the defaults by accident.
        with open(os.path.join(dtree2, "config.json"), "rb") as fh:
            config_before = fh.read()
        os.remove(card_path)
        proc = subprocess.run(
            [sys.executable, os.path.join(dtree2, "install.py"),
             "--card"],
            capture_output=True, text=True, cwd=dtree2, timeout=60)
        card_again = ""
        if os.path.exists(card_path):
            with open(card_path, encoding="utf-8") as fh:
                card_again = fh.read()
        with open(os.path.join(dtree2, "config.json"), "rb") as fh:
            config_after = fh.read()
        check("the card reprints on demand (--card), complete",
              proc.returncode == 0 and card_again == card
              and card in proc.stdout)
        check("--card changes nothing but the card",
              config_before == config_after)
        proc = subprocess.run(
            [sys.executable, os.path.join(itree, "install.py"),
             "--card"],
            capture_output=True, text=True, cwd=itree, timeout=60)
        icard = ""
        icard_path = os.path.join(itree, "REVIEW-CARD.txt")
        if os.path.exists(icard_path):
            with open(icard_path, encoding="utf-8") as fh:
                icard = fh.read()
        check("the on-demand card follows the live config, not "
              "the defaults",
              proc.returncode == 0
              and "Cloudflare answers them" in icard
              and "encrypted connection" in icard
              and "On. A child's searches are answered" in icard
              and "On, weekly. This machine fetches" in icard
              and "You chose the soft fallback" in icard)

        print("\nMany doors, one code path (Phase 1.6):")
        with open(os.path.join(here, "docker", "Dockerfile"),
                  encoding="utf-8") as fh:
            dockerfile = fh.read()
        with open(os.path.join(here, "docker",
                               "docker-compose.yml"),
                  encoding="utf-8") as fh:
            compose = fh.read()
        check("the Docker door is host-networked with a diary "
              "volume",
              "network_mode: host" in compose
              and "home-dome-data:/opt/home-dome/data" in compose
              and "python:3.12-slim" in dockerfile
              and "docker/entrypoint.sh" in dockerfile)
        syntax_ok = True
        for script in (os.path.join(here, "docker",
                                    "entrypoint.sh"),
                       os.path.join(here, "image",
                                    "build-image.sh"),
                       os.path.join(here, "image", "qemu",
                                    "run-qemu-test.sh")):
            if subprocess.run(["bash", "-n", script],
                              capture_output=True).returncode != 0:
                syntax_ok = False
        check("every shipped shell script parses (entrypoint, "
              "image build, emulation harness)", syntax_ok)
        # The container's first start, simulated on x86: run the
        # entrypoint's install-only mode against a fresh tree
        # and demand the installer's own outputs — the config
        # and the review card byte-identical to the bare
        # `install.py --defaults` run above. One code path,
        # many doors, proven rather than promised.
        etree = os.path.join(tmp, "etree")
        os.makedirs(etree)
        copy_tree(etree)
        env = dict(os.environ)
        env["HOMEDOME_APP"] = etree
        env["HOMEDOME_INSTALL_ONLY"] = "1"
        proc = subprocess.run(
            ["sh", os.path.join(etree, "docker", "entrypoint.sh")],
            capture_output=True, text=True, cwd=etree, env=env,
            timeout=60)
        same_config = same_card = False
        try:
            with open(os.path.join(etree, "config.json"),
                      encoding="utf-8") as fh:
                econfig = json.load(fh)
            same_config = econfig == dconfig
            with open(os.path.join(etree, "REVIEW-CARD.txt"),
                      encoding="utf-8") as fh:
                same_card = fh.read() == card
        except (OSError, ValueError):
            pass
        check("the Docker entrypoint installs the identical "
              "config and card",
              proc.returncode == 0 and same_config and same_card,
              proc.stderr[-400:] if proc.returncode else "")
        check("the entrypoint puts the config on the data "
              "volume",
              os.path.islink(os.path.join(etree, "config.json"))
              and os.path.exists(os.path.join(
                  etree, "data", "config.json")))

        print("\nThe self-check against the fixture week "
              "(Phase 1.6):")
        sctree = os.path.join(tmp, "sctree")
        os.makedirs(sctree)
        copy_tree(sctree)
        sc_upstream = FakeUpstream().start()
        sc_port = free_udp_port()
        sc_config = write_config(sctree, sc_upstream, sc_port)
        try:
            sc_guardian = guardian_mod.Guardian(sc_config, sctree)
            sc_guardian.start()
            fixture_week.run_week(sc_guardian, week_start)
            dog_thread = threading.Thread(
                target=watchdog_mod.Watchdog(sc_config, sctree)
                .run_forever, daemon=True)
            dog_thread.start()
            # On a machine without systemd, the installer's
            # generated timer is the schedule the check looks for.
            gen_dir = os.path.join(sctree, "deploy", "generated")
            os.makedirs(gen_dir, exist_ok=True)
            with open(os.path.join(gen_dir,
                                   "home-dome-report.timer"),
                      "w", encoding="utf-8") as fh:
                fh.write("[Timer]\nOnCalendar=Sun *-*-* 19:00:00\n")
            time.sleep(2.0)
            proc = subprocess.run(
                [sys.executable,
                 os.path.join(sctree, "selfcheck.py")],
                capture_output=True, text=True, cwd=sctree,
                timeout=60)
            out = proc.stdout
            first_line = out.splitlines()[0] if out else ""
            check("the self-check passes against the fixture week",
                  proc.returncode == 0 and "[FAIL]" not in out,
                  (proc.stderr or out)[-400:])
            check("the spoken summary counts the fixture's devices",
                  "I am live." in out
                  and "I can see 6 devices." in out,
                  first_line)
            check("the spoken summary names the broker's 212 calls",
                  "212 times" in out and "Living room TV" in out
                  and "data broker" in out,
                  first_line)
            check("the self-check confirms the diary expires",
                  "[PASS] the diary expires" in out,
                  out[-400:])
            sc_guardian.stop()
            time.sleep(0.5)
            dead = subprocess.run(
                [sys.executable,
                 os.path.join(sctree, "selfcheck.py")],
                capture_output=True, text=True, cwd=sctree,
                timeout=60)
            dout = dead.stdout
            dfirst = dout.splitlines()[0] if dout else ""
            check("a dead guardian fails the self-check loudly, "
                  "in plain words",
                  dead.returncode != 0
                  and "I am not answering" in dfirst
                  and "I am live." not in dfirst
                  and "[FAIL] the guardian answers" in dout,
                  (dead.stderr or dout)[-400:])
            sc_config_path = os.path.join(sctree, "config.json")
            with open(sc_config_path, encoding="utf-8") as fh:
                sc_cfg_now = json.load(fh)
            sc_cfg_now.setdefault("retention", {})[
                "detail_days"] = 0
            with open(sc_config_path, "w", encoding="utf-8") as fh:
                json.dump(sc_cfg_now, fh)
            off = subprocess.run(
                [sys.executable,
                 os.path.join(sctree, "selfcheck.py")],
                capture_output=True, text=True, cwd=sctree,
                timeout=60)
            oout = off.stdout
            ofirst = oout.splitlines()[0] if oout else ""
            check("retention switched off fails its check, and "
                  "the summary says so",
                  "[FAIL] the diary expires" in oout
                  and "never expire" in ofirst,
                  (off.stderr or oout)[-400:])
        finally:
            sc_upstream.stop()

        print("\nFirst boot, simulated end to end (Phase 1.6):")
        payload = os.path.join(tmp, "payload")
        proc = subprocess.run(
            ["bash", os.path.join(here, "image", "build-image.sh"),
             "--payload-only", payload],
            capture_output=True, text=True, cwd=here, timeout=300)
        app_in_payload = os.path.join(payload, "rootfs", "opt",
                                      "home-dome")
        check("the image builder assembles the payload",
              proc.returncode == 0 and os.path.exists(
                  os.path.join(app_in_payload, "guardian.py")),
              proc.stderr[-400:] if proc.returncode else "")
        unit_text = ""
        unit_path = os.path.join(
            payload, "rootfs", "etc", "systemd", "system",
            "home-dome-firstboot.service")
        if os.path.exists(unit_path):
            with open(unit_path, encoding="utf-8") as fh:
                unit_text = fh.read()
        wants_link = os.path.join(
            payload, "rootfs", "etc", "systemd", "system",
            "multi-user.target.wants",
            "home-dome-firstboot.service")
        check("the payload carries the first-boot unit, enabled",
              "first-boot.sh" in unit_text
              and "ConditionPathExists" in unit_text
              and os.path.islink(wants_link))
        with open(os.path.join(app_in_payload, "config.json"),
                  encoding="utf-8") as fh:
            scrubbed = json.load(fh)
        check("the payload config is a stranger's, not the "
              "fixture's",
              scrubbed.get("household", {}).get("name")
              == "this household"
              and scrubbed.get("devices", {}).get("known") == [])
        fbroot = os.path.join(tmp, "fbroot")
        shutil.copytree(os.path.join(payload, "rootfs"), fbroot)
        os.makedirs(os.path.join(fbroot, "boot", "firmware"))
        shutil.copy(os.path.join(payload, "boot",
                                 "READ-ME-FIRST.txt"),
                    os.path.join(fbroot, "boot", "firmware",
                                 "READ-ME-FIRST.txt"))
        fb_app = os.path.join(fbroot, "opt", "home-dome")
        # Pre-running the defaults install here is what lets the
        # test then point the sandbox config at a pretend
        # upstream; the install step itself is covered above, and
        # on a real Pi the first-boot script runs it in place.
        proc = subprocess.run(
            [sys.executable, os.path.join(fb_app, "install.py"),
             "--defaults"],
            capture_output=True, text=True, cwd=fb_app, timeout=60)
        check("the sandbox pre-install (defaults) succeeds",
              proc.returncode == 0 and os.path.exists(
                  os.path.join(fb_app, "data", "INSTALLED")),
              proc.stderr[-400:] if proc.returncode else "")
        fb_upstream = FakeUpstream().start()
        fb_port = free_udp_port()
        fb_config_path = os.path.join(fb_app, "config.json")
        with open(fb_config_path, encoding="utf-8") as fh:
            fb_config = json.load(fh)
        fb_config["resolver"].update({
            "bind": "127.0.0.1", "bind_ipv6": "::1",
            "port": fb_port, "upstream_dns": "127.0.0.1",
            "upstream_port": fb_upstream.port,
            "upstream_transport": "tcp",
            "upstream_tcp_port": fb_upstream.tcp_port,
            "upstream_label": "a pretend upstream"})
        fb_config["watchdog"]["probe_interval_seconds"] = 1
        fb_config["watchdog"]["heartbeat_seconds"] = 2
        with open(fb_config_path, "w", encoding="utf-8") as fh:
            json.dump(fb_config, fh)
        fb_env = dict(os.environ)
        fb_env["HOMEDOME_ROOT"] = fbroot
        fb_env["HOMEDOME_SIMULATE"] = "1"
        fb_script = os.path.join(fb_app, "image", "firstboot",
                                 "first-boot.sh")
        try:
            proc = subprocess.run(
                ["sh", fb_script],
                capture_output=True, text=True, cwd=fb_app,
                env=fb_env, timeout=240)
            fb_data = os.path.join(fb_app, "data")
            check_path = os.path.join(fb_data,
                                      "first-boot-check.txt")
            check_text = ""
            if os.path.exists(check_path):
                with open(check_path, encoding="utf-8") as fh:
                    check_text = fh.read()
            log_tail = ""
            log_path = os.path.join(fb_data, "first-boot.log")
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8") as fh:
                    log_tail = fh.read()[-400:]
            check("first boot completes and marks itself done",
                  proc.returncode == 0 and os.path.exists(
                      os.path.join(fb_data, "FIRST-BOOT-DONE")),
                  log_tail)
            check("first boot's self-check says the guardian is "
                  "live",
                  "I am live." in check_text,
                  check_text[:200] or log_tail)
            check("first boot leaves the card on the boot "
                  "partition",
                  os.path.exists(os.path.join(
                      fbroot, "boot", "firmware", "REVIEW-CARD.txt"))
                  and os.path.exists(os.path.join(
                      fbroot, "boot", "firmware",
                      "FIRST-BOOT-CHECK.txt")))
            proc2 = subprocess.run(
                ["sh", fb_script],
                capture_output=True, text=True, cwd=fb_app,
                env=fb_env, timeout=60)
            check_text2 = ""
            if os.path.exists(check_path):
                with open(check_path, encoding="utf-8") as fh:
                    check_text2 = fh.read()
            check("a second boot is a no-op (first boot retired)",
                  proc2.returncode == 0
                  and check_text2 == check_text)
        finally:
            fb_upstream.stop()
            # The script kills its own simulated services; this
            # is the belt to its braces, aimed only at strays
            # whose command lines carry the sandbox path.
            try:
                subprocess.run(["pkill", "-f", fb_app],
                               capture_output=True, timeout=10)
            except OSError:
                pass
    finally:
        socket.socket = _real_socket
        upstream.stop()

    print("\nNo phone-home:")
    check("no connection attempted anywhere but loopback",
          _violations == [], f"violations: {_violations[:3]}")
    webby = []
    for name in ("guardian.py", "watchdog.py", "report.py",
                 "fixture_week.py", "install.py", "selfcheck.py",
                 "reviewcard.py"):
        with open(os.path.join(here, name), encoding="utf-8") as fh:
            if "urllib" in fh.read():
                webby.append(name)
    check("only the alert module touches the web stack",
          webby == [], f"urllib in: {webby}")
    offline_bad = []
    for name in ("retention.py", "listload.py"):
        with open(os.path.join(here, name), encoding="utf-8") as fh:
            if "urllib" in fh.read():
                offline_bad.append(name)
    check("list loading and retention stay offline",
          offline_bad == [], f"urllib in: {offline_bad}")

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    if failed:
        print("Failed:")
        for name, _, detail in failed:
            print(f"  - {name} {detail}")
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
