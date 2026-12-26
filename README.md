# Home Dome

A dome for the house.

[Iron Dome](https://github.com/nickstrooo-bot/iron-dome-honeypot)
watches a small business's website: a passive decoy that
notices intruders, wastes their time, and writes everything down in
plain language. Home Dome is the same doctrine moved indoors — a
small guardian that sits at a home's DNS door, stops the calls a
household never asked for, and once a week explains itself in words
a person can understand, out loud, in under two minutes.

It is a gift. It is free, open source (MIT), and it will stay that
way. It was built to be given away — proof, like its sibling, that
the same tools people worry about can be aimed deliberately at
looking after ordinary families. See MISSION.md.

## What it does (phase 1.6: a guardian worth trusting, in ten minutes)

Every device in a home asks DNS questions all day: *where is this
name?* Point those questions at the guardian and it will:

- **Stop the unwanted calls.** Trackers, advertising networks, data
  brokers, malware and phishing addresses — and, on the children's
  devices, social and gambling sites — get a dead-end answer and
  never leave the house. Two layers of lists: the household's own
  small, hand-checked files in `blocklists/` (readable, editable,
  yours), merged over a bundled snapshot of the big public curated
  lists — just over a million domains, with provenance and licences
  recorded in `lists/PROVENANCE.md`. Your allowlist beats every
  list, and a snapshot that fails its integrity check is refused
  whole, with an alert, never half-used.
- **Notice strangers.** The first question from a device the
  household has never named raises a plain-language alert, once.
- **Explain itself weekly.** A report written to be read aloud:
  how many questions were asked, how many were stopped, which
  device was loudest and which company it was calling — the
  attribution pack names over 400 companies ("Google's ad
  network", "Comscore's audience tracker") — what happened on the
  children's devices, what new arrived, how this week compares
  with last week in sentences, the upstream resolver named once,
  and one honest verdict — *a quiet week*, or *worth a look*.
  Hear it before you install anything: [sample-report.txt](sample-report.txt)
  is a real report generated from a fictional family's simulated
  fortnight.
- **Refuse to die quietly.** A watchdog asks the guardian a real
  question every few seconds. If the guardian stops answering, the
  watchdog says so — immediately, in an alert, and again in the
  weekly report. A dead week is never dressed up as a quiet week.
  The watchdog also speaks up before the machine's disk can fill.
- **Forget on schedule.** The detailed log — every question, every
  device — is kept for eight weeks, then folded into weekly counts
  (no domains, no devices' diaries) and deleted. Pruning is
  automatic. A diary that never ends would be a privacy harm under
  this project's own law, and a full disk would kill the guardian;
  retention answers both.
- **Offer the children's extra switch.** SafeSearch forcing, off
  unless chosen at install: for children's devices only, searches
  are answered with a signpost to the search engines' own safe
  versions (Google SafeSearch, YouTube Restricted Mode, Bing
  strict, DuckDuckGo safe) — the standard DNS CNAME technique. It
  flips the services' own switches; it cannot see inside searches,
  and a browser doing its own encrypted DNS walks around it. The
  installer says exactly that before asking.

## What it refuses to do

These are the rails, and they are the point (SAFETY.md has the full
checklist):

- **Metadata only.** The guardian sees which names devices ask
  about. It never sees, stores, or inspects the content of anyone's
  traffic — not the pages, not the messages, not anything inside.
- **Nothing leaves the home unchosen.** No telemetry, no account,
  no cloud, no phone-home. The complete list of outbound paths is
  short enough to print: (a) DNS lookups to the one upstream
  resolver you chose at install — the installer asks that question
  out loud, in plain language, including who will see your
  questions and whether the road to them is encrypted (DNS over
  TLS) or in the clear; (b) alerts to your own webhook, if you set
  one — the installer says what an alert reveals before you choose
  it; and (c) *only if you turn it on*, a scheduled fetch of the
  same public blocklist files anyone can download — a plain fetch
  of a public file, carrying no account, no key, and nothing about
  your household. It is off by default; the offline alternative
  (bring a list bundle in on a USB stick) always exists. The
  self-test proves the guardian's own behaviour with a socket
  guard, and proves the update fetch carries nothing about the
  household.
- **Local or nothing.** If every computer of ours vanished tomorrow,
  an installed Home Dome would keep working forever. That is the
  CUJO lesson, learned from their graveyard: a protection box that
  dies when a company does is a brick with a brand on it.

## Install — the ten-minute story

**The image path (a Raspberry Pi).** Flash the Home Dome image
to a microSD card, put it in the Pi, plug the Pi into your
router, power on. The Pi installs the guardian itself with the
standard choices, starts it, checks itself, and leaves two
files on the card's boot partition: its **review card** (what
was chosen for your house, in plain words, with the one line
that changes each choice) and its **self-check**, which opens
with the guardian speaking: *"I am live. I can see N devices…"*
The one job left is pointing your router's DNS at the Pi —
step-by-step guides for each router family are in
[docs/routers/](docs/routers/). Building the image, and flashing
it safely (checksum first), is in [image/README.md](image/README.md).
A finished image — built and boot-tested by the project's own
pipeline — is linked from the
[Releases page](https://github.com/nickstrooo-bot/home-dome/releases).

**The same guardian, other doors.** No Pi? Nothing about the
guardian is Pi-shaped:

- a **spare laptop, desktop or mini-PC** running Debian/Ubuntu:
  `python3 install.py --defaults`, then the same review card,
  the same router step, the same self-check (DEPLOY.md §1);
- **Docker**, on any always-on machine that runs it:
  `cd docker && docker compose up -d` — one command, and the
  container's first start runs the very same defaults install
  ([docker/README.md](docker/README.md));
- a **virtual machine** (free VirtualBox or UTM) on a computer
  that stays on — with its network set to *bridged*, the one
  setting that decides whether the route works (DEPLOY.md §1).

Every door runs one code path: `install.py --defaults`, the
review card, `python3 selfcheck.py`. Prefer to be asked?
`python3 install.py` asks seven questions, each explained
before you answer — household name, alerts, profile, the
upstream question (who answers allowed questions, and whether
that road is encrypted), SafeSearch, scheduled list updates
(off unless you say yes), and the failure choice (loud, or a
soft fallback that quietly stops filtering) — then runs the
same preflight, in plain words. Uninstall, everywhere, is
`python3 install.py --uninstall`. DEPLOY.md walks through all
of it slowly.

**What is verified, and what is not — stated here, not buried.**
The defaults install, the review card, the self-check and the
first-boot flow are exercised end to end by the self-test
(`python3 selftest.py`), including a simulated first boot. The
first-boot flow has also been run inside the stock Raspberry
Pi OS image's own arm64 filesystem under QEMU emulation
([image/qemu/](image/qemu/)) — the image's own Python running
the real install and first boot. And the finished image itself
— assembled by the project's own pipeline on a GitHub Actions
runner — has booted end to end under emulation: a stand-in
generic kernel against the image's real root filesystem, first
boot completed, all six markers found, the guardian live and
answering ([image/README.md](image/README.md) tells the whole
run-by-run story). What has *not* happened yet: a boot on a
real Pi. The emulated boot used a stand-in kernel — the Pi's
own kernel and firmware path is unproven — and the two-week
soak on real hardware with a non-technical owner has not
happened. That soak is the release gate, and it stands.

## The architecture, honestly

Home Dome's guardian is a small DNS resolver written in the Python
standard library — no dependencies at all. We considered wrapping
AdGuard Home or Pi-hole instead, and they are fine tools; if all you
want is blocking, use them in good health. We built our own for
three reasons: the whole system can be read in an afternoon and
audited by anyone; the self-test can prove its behaviour end to end,
including the no-phone-home proof, which a foreign binary would make
impossible; and the parts that are actually this project's
contribution — the curated policy in plain categories, the
new-device alerts, the watchdog, and the report a parent can
understand — are the parts no existing tool was offering. The
trade-off is ours to carry: a hand-written resolver must be
maintained like one. It speaks DNS over UDP and TCP, on IPv6 as
well as IPv4 where the machine offers it, caches answers only for
their TTL, forwards over whichever upstream transport you chose
(plain UDP/TCP, or encrypted DNS over TLS), and answers blocked
questions with 0.0.0.0 or NXDOMAIN, your choice. Its worker
threads are bounded — under a flood it sheds load instead of
growing — and its packet parser is fuzz-tested in the suite: 400
malformed packets, on the decision path and on the wire, must
never crash it. On DNSSEC, honesty: the guardian asks its
upstream to validate (it sets the DNSSEC OK bit) and passes the
upstream's authenticated answer bit through untouched — the
Python standard library cannot verify signatures itself, and this
README will not pretend otherwise. A local recursive resolver
(Unbound and friends) is the documented alternative for households
that want validation of their own; DEPLOY.md points at it.

A testing note, in the open: the machine this was built on forbids
loopback UDP in its sandbox, so the self-test's live wire checks run
over TCP while the decision path is also driven directly. Same code,
same answers; on a normal machine both transports are exercised by
real traffic from the first minute.

## Files

| File | What it is |
|---|---|
| `guardian.py` | The DNS resolver: policy, device registry, logging, heartbeat, cache |
| `watchdog.py` | The watchdog: probes the guardian, alerts on death, restarts, records, watches the disk |
| `report.py` | The weekly plain-language report generator |
| `alerts.py` | Alert delivery: file always, your webhook if you set one |
| `install.py` | The installer (and uninstaller): seven questions, preflight, generated systemd units |
| `listload.py` | The offline half of the list engine: parsing, integrity checks, install and rollback. No network code |
| `lists.py` | The list tool: `status`, `update` (the one sanctioned fetch), `import` (USB), `rollback` |
| `lists/` | The bundled curated snapshot (a million-plus domains), its manifest, and `PROVENANCE.md` |
| `retention.py` | Log expiry: folds detail older than eight weeks into weekly counts and deletes it |
| `blocklists/` | The household's own blocking policy, by category, readable and editable |
| `descriptions.json` | Plain-language company names for 400+ domains, used by the report |
| `config.json` | Household name, devices, profile, upstream, alerts, SafeSearch, retention |
| `fixture_week.py` | The fictional Hartley family's simulated weeks |
| `make_sample.py` | Regenerates `sample-report.txt` from those weeks |
| `sample-report.txt` | What the weekly report sounds like |
| `selftest.py` | 101 checks: the 31 phase-1 checks plus list scale and rollback, cache, IPv6, DNS over TLS, DNSSEC honesty, fuzz survival, SafeSearch, retention, preflight, the no-phone-home proof, the defaults install, the review card, the self-check, and the first-boot flow |
| `deploy/` | systemd units for the guardian and the watchdog, plus the report and list timers; the installer also generates a set into `deploy/generated/` |

## What this is not (yet)

Phase 1.5 hardened the DNS door; it did not grow new senses. The
guardian still cannot see devices that do their own encrypted DNS
(DoH inside browsers and TVs walks around any DNS guardian) —
*noticing* that bypass is a phase-2 detection problem, and this
README will not claim it solved. It does not watch the local
network itself — the passive device watcher and the indoor canary
(a decoy device nothing legitimate should ever touch) are phase 2,
and sharing sightings between households is phase 3, being
redesigned as a library, not a platform: households would publish
and pull signed lists, and no central server of ours would ever
receive a sighting, because that server would be us touching it.
It runs no DHCP server, so the router still hands out addresses.
If the whole guardian machine dies, the watchdog dies with it —
the install-time resilience choice is the household's answer to
that, stated plainly, not a fix. And it cannot see inside
encrypted traffic, and never will: it can say the camera talks to
a broker every night, and it cannot and must not read what the
camera says. That limit is a rail, and it is also the truth.

## License

MIT. Take it, run it, improve it, give it to your neighbours.
That is what it's for.
