# Home Dome

A dome for the house.

Iron Dome watches a small business's website: a passive decoy that
notices intruders, wastes their time, and writes everything down in
plain language. Home Dome is the same doctrine moved indoors — a
small guardian that sits at a home's DNS door, stops the calls a
household never asked for, and once a week explains itself in words
a person can understand, out loud, in under two minutes.

It is a gift. It is free, open source (MIT), and it will stay that
way. It was built to be given away — proof, like its sibling, that
the same tools people worry about can be aimed deliberately at
looking after ordinary families. See MISSION.md.

## What it does (phase 1: the DNS guardian)

Every device in a home asks DNS questions all day: *where is this
name?* Point those questions at the guardian and it will:

- **Stop the unwanted calls.** Trackers, advertising networks, data
  brokers, malware and phishing addresses — and, on the children's
  devices, social and gambling sites — get a dead-end answer and
  never leave the house. The lists are small, hand-checked starter
  lists you can read and edit; nothing is hidden inside the code.
- **Notice strangers.** The first question from a device the
  household has never named raises a plain-language alert, once.
- **Explain itself weekly.** A report written to be read aloud:
  how many questions were asked, how many were stopped, which
  device was loudest and what kind of company it was calling
  ("a data broker your TV tried to call 212 times"), what happened
  on the children's devices, what new arrived, and one honest
  verdict — *a quiet week*, or *worth a look*. Hear it before you
  install anything: [sample-report.txt](sample-report.txt) is a
  real report generated from a fictional family's simulated week.
- **Refuse to die quietly.** A watchdog asks the guardian a real
  question every few seconds. If the guardian stops answering, the
  watchdog says so — immediately, in an alert, and again in the
  weekly report. A dead week is never dressed up as a quiet week.

## What it refuses to do

These are the rails, and they are the point (SAFETY.md has the full
checklist):

- **Metadata only.** The guardian sees which names devices ask
  about. It never sees, stores, or inspects the content of anyone's
  traffic — not the pages, not the messages, not anything inside.
- **Nothing leaves the home.** No telemetry, no account, no cloud,
  no phone-home — not even to check for updates. The household's log
  is the household's. The only outbound traffic is the upstream DNS
  lookup you configure and, if you configure one, your own alert
  webhook. The self-test proves this with a socket guard that fails
  the run if anything reaches for the internet.
- **Local or nothing.** If every computer of ours vanished tomorrow,
  an installed Home Dome would keep working forever. That is the
  CUJO lesson, learned from their graveyard: a protection box that
  dies when a company does is a brick with a brand on it.

## Install

One command, three questions:

```
python3 install.py
```

It asks what the report should call your household, where alerts
should go (a file, or your own webhook), and which protection
profile you want — *family*, *standard*, or *light*. Then it prints
the two manual steps (start the guardian; point your router's DNS
at it), which DEPLOY.md walks through slowly, including the
Raspberry Pi version. Uninstall is `python3 install.py --uninstall`.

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
maintained like one. It speaks DNS over UDP and TCP, forwards over
whichever you configure, and answers blocked questions with
0.0.0.0 or NXDOMAIN, your choice.

A testing note, in the open: the machine this was built on forbids
loopback UDP in its sandbox, so the self-test's live wire checks run
over TCP while the decision path is also driven directly. Same code,
same answers; on a normal machine both transports are exercised by
real traffic from the first minute.

## Files

| File | What it is |
|---|---|
| `guardian.py` | The DNS resolver: policy, device registry, logging, heartbeat |
| `watchdog.py` | The watchdog: probes the guardian, alerts on death, restarts, records |
| `report.py` | The weekly plain-language report generator |
| `alerts.py` | Alert delivery: file always, your webhook if you set one |
| `install.py` | The installer (and uninstaller) |
| `blocklists/` | The blocking policy, by category, readable and editable |
| `descriptions.json` | Plain-language names for known domains, used by the report |
| `config.json` | Household name, devices, profile, upstream, alerts |
| `fixture_week.py` | The fictional Hartley family's simulated week |
| `make_sample.py` | Regenerates `sample-report.txt` from that week |
| `sample-report.txt` | What the weekly report sounds like |
| `selftest.py` | 31 checks: installer, blocking, per-device rules, new-device alert, watchdog death and recovery, the report, and the no-phone-home proof |
| `deploy/` | systemd units for the guardian and the watchdog |

## What this is not (yet)

Phase 1 is the DNS door only. It does not yet watch the local
network itself — the passive device watcher and the indoor canary
(a decoy device nothing legitimate should ever touch) are phase 2,
and sharing sightings of bad domains between households that opt in
— the co-op layer, the way Iron Dome's Ledger pools its domes — is
phase 3. It also cannot see inside encrypted traffic, and never
will: it can say the camera talks to a broker every night, and it
cannot and must not read what the camera says. That limit is a
rail, and it is also the truth.

## License

MIT. Take it, run it, improve it, give it to your neighbours.
That is what it's for.
