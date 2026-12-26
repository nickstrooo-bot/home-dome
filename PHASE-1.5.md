# PHASE-1.5.md — "A guardian worth trusting": what was built

Built 2026-12-25/26 against the spec in COMPETITIVE-AUDIT.md (the
audit itself is a dated artifact and is unchanged). The repo stayed
private throughout; everything below was built and tested locally.

## The six items

1. **List engine.** A bundled curated snapshot of **1,001,820
   domains** (malware 270,860; adult 314,852; gambling 115,089;
   social 8,245; ads-trackers 292,774), built at build time from
   StevenBlack's unified hosts (MIT), OISD Big, and HaGeZi's
   Multi / TIF-medium / Fake / NSFW / Gambling-medium / Social
   lists (list data GPL-3.0; OISD free with attribution — full
   provenance, per-source counts and SHA-256 hashes in
   `lists/PROVENANCE.md` and `lists/current/manifest.json`).
   Household lists merge over the snapshot; the household
   allowlist beats everything. Sets are integrity-checked and
   refused whole on any problem, with a plain-language alert.
   Install keeps the previous set; `lists.py rollback` restores
   it. Updates: owner-scheduled fetch of the public files (off by
   default, disclosed at install, proven by the self-test to carry
   nothing about the household) or offline `lists.py import`.
   Updates must pass floors (≥100,000 total, no category below
   half its current size) or they are refused untouched.
2. **Resolver hardening.** IPv6 serving (v4+v6, UDP+TCP) with
   graceful degradation and an alert if v6 is unavailable;
   TTL-respecting cache (txid rewritten, blocked/local answers
   never cached); DNS-over-TLS upstream as an install-time choice
   asked aloud in plain language (default: Quad9 over DoT — the
   silent plaintext default is gone); DNSSEC in "ask the upstream"
   mode (DO bit set, AD bit passed through — stdlib cannot verify
   signatures, and the docs say so); bounded worker pool (64)
   that sheds load instead of growing threads; a 400-packet fuzz
   pass over the parser and the wire, zero crashes.
3. **Retention.** Detail expires by default: 56 days, then folded
   into weekly aggregates (week × device × action × category, no
   domains) and deleted. The guardian prunes at startup and every
   ~6 hours; pruning can never take the guardian down. The
   watchdog alerts when free disk falls below 250 MB.
4. **Grown-up installer.** Seven questions (the three originals
   plus upstream-asked-aloud, SafeSearch, scheduled updates, and
   the resilience choice), plain-language preflight (port 53,
   IPv6, the router-relay warning), and generated systemd units —
   guardian, watchdog, weekly report timer, list timer if chosen —
   activated only by a deliberate `install.py --systemd` as root.
5. **Attribution pack v1 + trends.** `descriptions.json` grew from
   23 to **409 companies**; in the fixture weeks every blocked
   caller a real household would recognise is named. The weekly
   report now carries a "Compared with the week before" section
   in sentences and names the upstream once, with whether the
   road is encrypted.
6. **SafeSearch / restricted mode.** Off by default, on by
   install choice, children's devices only, via the standard DNS
   CNAME signposts (Google → forcesafesearch, YouTube →
   restrictmoderate, Bing → strict, DuckDuckGo → safe). Limits
   documented where the choice is made.

## Tests

`python3 selftest.py` — **73/73 checks pass**: all 31 Phase 1
checks unchanged in name and meaning, plus 42 new ones covering
every claim above, all under the socket guard (zero non-loopback
connection attempts; the one sanctioned fetch proven clean).

## The release gate, honestly (from COMPETITIVE-AUDIT.md)

- ≥200k curated entries + lawful updates: **met** (1,001,820).
- Bypass preflight telling the truth: **met** (router-relay
  warning; DoH limits stated at install and in the docs).
- Retention on by default: **met**.
- Every README claim covered by the self-test or removed: **met**
  for this tree.
- Two-week soak on real Pi hardware with a non-technical owner
  who understood the report: **not met** — no hardware, no soak.
  This is the remaining gate, and it is the owner's call, like
  the release itself.

## Residuals Phase 1.5 does not close

- Devices doing their own encrypted DNS (DoH) bypass the guardian
  entirely; *detecting* that is Phase 2. No DHCP server (the
  router still assigns addresses, so router-relay and randomised
  MACs still blur device identity). Whole-box death is still
  silent — the watchdog shares the machine; the install-time
  resilience choice is the household's mitigation, not a fix.
  DNSSEC is ask-and-trust-the-AD-bit, not local validation.
  Device identification is still IP + hand-typed names (Fing's
  moat stands; the lawful local-fingerprinting answer is
  Phase 2). The list snapshot decays from the day it ships for
  any household that leaves updates off — that is the owner's
  law working as intended, and the import path is the answer.
