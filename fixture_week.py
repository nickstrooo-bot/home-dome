"""The Hartley week — a fictional household, simulated.

Nobody real lives here. The Hartleys of Millbrook are invented, and
so is every device and every question in this file. The fixture
exists for two honest reasons:

  1. The self-test drives a full week of traffic through the real
     guardian code and checks what the guardian did with it.
  2. The sample report in this repository (sample-report.txt) is
     generated from this week, so anyone can hear what the product
     sounds like before installing anything.

The shape of the week is deliberate:
  * The living room TV is the loud one. It calls a data broker
    (metrics.viddata-broker.com) exactly 212 times, plus a steady
    drip of ad and tracker calls. TVs do this. That is the point.
  * Wren's tablet is a child's device: school and games, a handful
    of tracker calls, and a few tries at social sites the family
    profile stops.
  * The phones and laptop are ordinary: news, mail, work, weather.
  * The doorbell mostly talks to its maker, which is allowed, and
    is named in the report so the household can judge it.
  * On Wednesday, a device nobody has named arrives and starts
    asking questions. One new-device alert. One line in the report.
"""

import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


class FakeUpstream:
    """A pretend upstream resolver on loopback, for tests and samples.

    Answers every A question with 192.0.2.55 — an address in the
    TEST-NET-1 range reserved for documentation (RFC 5737). It is not
    a real server and no real traffic ever goes there; it exists so
    the guardian has something to forward to inside the test.
    """

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp_sock.bind(("127.0.0.1", 0))
        self.tcp_port = self.tcp_sock.getsockname()[1]
        self.tcp_sock.listen(50)
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.tcp_thread = threading.Thread(target=self._serve_tcp,
                                           daemon=True)
        # Test instrumentation: how many questions reached the
        # upstream (the cache tests count these), and whether to set
        # the DNSSEC AD bit on answers (the pass-through test).
        self.requests = 0
        self.ad_bit = False

    def _answer(self, data):
        if len(data) < 12:
            return None
        self.requests += 1
        txid = data[:2]
        qend = 12
        while qend < len(data) and data[qend] != 0:
            qend += data[qend] + 1
        qend += 1  # the zero byte itself
        if qend + 4 > len(data):
            return None
        qtype = struct.unpack(">H", data[qend:qend + 2])[0]
        qend += 4  # qtype + qclass
        question = data[12:qend]
        flags = 0x81A0 if self.ad_bit else 0x8180
        header = txid + struct.pack(">HHHHH", flags, 1, 1, 0, 0)
        if qtype == 28:  # AAAA: a documentation-range IPv6 address
            rdata = socket.inet_pton(socket.AF_INET6, "2001:db8::55")
        else:
            rdata = socket.inet_aton("192.0.2.55")
        answer = struct.pack(">HHHIH", 0xC00C, qtype, 1, 60,
                             len(rdata)) + rdata
        return header + question + answer

    def _serve(self):
        self.sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                data, addr = self.sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            response = self._answer(data)
            if response is None:
                continue
            try:
                self.sock.sendto(response, addr)
            except OSError:
                break

    def _serve_tcp(self):
        self.tcp_sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self.tcp_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(5)
                try:
                    header = conn.recv(2)
                    if len(header) < 2:
                        continue
                    (size,) = struct.unpack(">H", header)
                    data = b""
                    while len(data) < size:
                        chunk = conn.recv(size - len(data))
                        if not chunk:
                            break
                        data += chunk
                    response = self._answer(data)
                    if response is not None:
                        conn.sendall(
                            struct.pack(">H", len(response)) + response)
                except OSError:
                    continue

    def start(self):
        self.thread.start()
        self.tcp_thread.start()
        return self

    def stop(self):
        self._stop.set()
        self.sock.close()
        self.tcp_sock.close()

TV = "192.168.1.40"
TABLET = "192.168.1.51"
PHONE = "192.168.1.52"
LAPTOP = "192.168.1.53"
DOORBELL = "192.168.1.60"
STRANGER = "192.168.1.77"


def make_packet(domain, qtype=1, txid=0x1000):
    header = struct.pack(">HHHHHH", txid, 0x0100, 1, 0, 0, 0)
    qname = b"".join(bytes([len(p)]) + p.encode()
                     for p in domain.split(".")) + b"\x00"
    return header + qname + struct.pack(">HH", qtype, 1)


def week_plan():
    """(day_offset, device_ip, domain, count) rows for one week."""
    rows = []
    for day in range(7):
        # The TV and its broker: 30,30,30,30,30,30,32 = 212 calls.
        broker_calls = 32 if day == 6 else 30
        rows.append((day, TV, "metrics.viddata-broker.com", broker_calls))
        rows.append((day, TV, "doubleclick.net", 18))
        rows.append((day, TV, "scorecardresearch.com", 12))
        rows.append((day, TV, "www.netflix.com", 6))
        rows.append((day, TV, "www.youtube.com", 9))
        # The tablet: school, games, trackers, and three tries a day
        # at a social site the family profile stops.
        rows.append((day, TABLET, "www.khanacademy.org", 14))
        rows.append((day, TABLET, "play.minecraft.net", 11))
        rows.append((day, TABLET, "google-analytics.com", 7))
        rows.append((day, TABLET, "www.tiktok.com", 3))
        rows.append((day, TABLET, "graph.facebook.com", 4))
        rows.append((day, TABLET, "weather.com", 2))
        # The phone: ordinary adult traffic, social allowed.
        rows.append((day, PHONE, "www.bbc.co.uk", 16))
        rows.append((day, PHONE, "mail.google.com", 20))
        rows.append((day, PHONE, "www.instagram.com", 8))
        rows.append((day, PHONE, "googletagmanager.com", 5))
        rows.append((day, PHONE, "www.metoffice.gov.uk", 3))
        # The laptop: work and reading.
        rows.append((day, LAPTOP, "www.theguardian.com", 12))
        rows.append((day, LAPTOP, "github.com", 9))
        rows.append((day, LAPTOP, "en.wikipedia.org", 7))
        rows.append((day, LAPTOP, "hotjar.com", 2))
        # The doorbell talks to its maker, all week, all allowed.
        rows.append((day, DOORBELL, "api.doorbell-maker.example.com", 24))
        rows.append((day, DOORBELL, "time.windows.com", 4))
    # Wednesday (day 2): a device nobody named arrives.
    rows.append((2, STRANGER, "www.google.com", 5))
    rows.append((2, STRANGER, "connectivitycheck.gstatic.com", 3))
    rows.append((3, STRANGER, "www.google.com", 4))
    # One phishing try from the laptop, on Friday. Stopped, and the
    # verdict line in the report says the week is worth a look.
    rows.append((4, LAPTOP, "your-package-held.com", 1))
    return rows


def week_plan_2():
    """The second week: same household, a few honest changes.

    The TV's broker calls are identical (212 — the trend line in
    the report should say 'the same'), its ad calls rise, Wren
    tries the social site more often, and the doorbell — after a
    quiet update nobody remembers approving — calls the TV's data
    broker three times. The stranger from week one is known by
    now and asks its ordinary questions. No phishing this week:
    the verdict should come out quiet, and earn it.
    """
    rows = []
    for day in range(7):
        broker_calls = 32 if day == 6 else 30
        rows.append((day, TV, "metrics.viddata-broker.com", broker_calls))
        rows.append((day, TV, "doubleclick.net", 26))
        rows.append((day, TV, "scorecardresearch.com", 12))
        rows.append((day, TV, "www.netflix.com", 6))
        rows.append((day, TV, "www.youtube.com", 9))
        rows.append((day, TABLET, "www.khanacademy.org", 14))
        rows.append((day, TABLET, "play.minecraft.net", 11))
        rows.append((day, TABLET, "google-analytics.com", 7))
        rows.append((day, TABLET, "www.tiktok.com", 5))
        rows.append((day, TABLET, "graph.facebook.com", 4))
        rows.append((day, TABLET, "weather.com", 2))
        rows.append((day, PHONE, "www.bbc.co.uk", 16))
        rows.append((day, PHONE, "mail.google.com", 20))
        rows.append((day, PHONE, "www.instagram.com", 8))
        rows.append((day, PHONE, "googletagmanager.com", 5))
        rows.append((day, PHONE, "www.metoffice.gov.uk", 3))
        rows.append((day, LAPTOP, "www.theguardian.com", 12))
        rows.append((day, LAPTOP, "github.com", 9))
        rows.append((day, LAPTOP, "en.wikipedia.org", 7))
        rows.append((day, LAPTOP, "hotjar.com", 2))
        rows.append((day, DOORBELL, "api.doorbell-maker.example.com", 24))
        rows.append((day, DOORBELL, "time.windows.com", 4))
        rows.append((day, STRANGER, "www.google.com", 4))
    rows.append((3, DOORBELL, "metrics.viddata-broker.com", 3))
    return rows


def run_week(guardian, week_start_ts, plan=None):
    """Drive the plan through the guardian's real decision path.

    Timestamps are rewritten afterwards so the log reads as a week;
    the decisions (blocked or allowed, and the alerts) are the
    guardian's own, made by the same code that runs live.
    """
    if plan is None:
        plan = week_plan()
    real_time = time.time
    try:
        for day, ip, domain, count in plan:
            moment = week_start_ts + day * 86400 + 3600
            time.time = lambda m=moment: m
            packet = make_packet(domain)
            for _ in range(count):
                guardian.handle_query(packet, ip)
    finally:
        time.time = real_time
    # handle_query stamps rows with time.time() at call time; the
    # monkeypatch above set those stamps. Device first_seen values
    # came from the same clock, so the week is internally consistent.
    return guardian
