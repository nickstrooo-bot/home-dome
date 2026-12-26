# Home Dome — Competitive Audit

**Date:** December 25, 2026
**Subject:** Home Dome Phase 1 (`~/workspace/home-dome/`, private, not released) vs. the
existing home-network protection field.
**Question from the owner:** where are we missing things, and where are we winning?
**Standing law (owner, Dec 25, 2026), treated here as a scoring dimension, not a
footnote:** households stay locked down to themselves — *"we don't touch anything;
they just use this to keep themselves secure."*

Method: Home Dome scored from its own code, docs, and self-test (re-run during this
audit: **31/31 checks pass**). Rivals scored from the prior landscape research
(`~/workspace/iron-dome/WIFI-PRODUCT-RESEARCH.md`) plus live re-verification of
dated facts (prices, plan limits, end-of-life status, privacy architecture) on
Dec 25, 2026. Where a number comes from a third-party test rather than the vendor,
it is labelled as such.

---

## 0. What Home Dome Phase 1 actually is — the honest baseline

Measured from the tree, not the README:

- **Visibility:** DNS query metadata only — device IP, domain, query type, action,
  category. No flows, no destination IPs, no ports, no byte counts, no LAN traffic,
  no content. It cannot see anything that does not ask it a DNS question.
- **Blocking:** suffix matching against **112 hand-listed entries** in 7 readable
  text files (trackers 25, data-brokers 25, ads 20, social 12, adult 10,
  gambling 10, malware 10). No subscriptions, no update mechanism, no wildcard or
  regex rules, no allowlist/exception system (you edit the text file), no
  reputation lookups, no heuristics for newly registered or algorithm-generated
  domains.
- **Resolver:** hand-written, Python standard library only (~1,750 lines total
  across the project). UDP + TCP serving, plain UDP/TCP forwarding to one
  upstream (shipped default **9.9.9.9, unencrypted**). No cache, no DNSSEC
  validation, no encrypted upstream (DoT/DoH), no encrypted downstream, IPv4 only.
- **Device identity:** by source IP address only, against names the household
  typed into `config.json`. No MAC, no hostname, no vendor lookup, no fingerprinting.
  A device is "new" the first time an unknown IP asks a DNS question.
- **Alerts:** a file on the box, always; one optional webhook the household
  configures itself. No push, email, or app built in.
- **Reporting:** one weekly plain-language text report, written to be read aloud —
  totals, top-3 blocked callers, categories, per-device lines, a children's
  section, new arrivals, the guardian's own downtime, one verdict. Plain-language
  company descriptions exist for **23 domains**; everything else falls back to a
  generic category phrase ("a data broker"). The report runs when the household
  runs it (or hand-adds a cron line).
- **Privacy architecture:** no account, no cloud, no telemetry, no update checks,
  no web interface. The self-test's socket guard proves no connection except
  loopback during a simulated week. Two honest exceptions to "nothing leaves":
  allowed DNS questions go to the configured upstream resolver (that is how DNS
  works), and alert webhooks go where the household points them.
- **Failure behaviour:** if the guardian is the only DNS server and it dies, the
  house loses name resolution — loudly, by design. The watchdog probes every
  30 s, declares death after two failed checks, alerts, can run a configured
  restart command, and writes the outage into the weekly report. The systemd
  units add `Restart=on-failure`/`always`. But the watchdog lives on the same
  machine: if the box, its power, or its network dies, the watchdog dies with it
  and no alert can leave.
- **Cost:** $0 software, runs on a Pi or spare machine the household already owns.
  No subscription exists to lapse.

Everything below is scored against that baseline — not against the roadmap.

---

## 1. The comparison, rival by rival

Scoring key for each dimension: ● strong · ◐ partial · ○ weak/absent.
"Owner's law" grades how completely the household's data and fate stay in the
household's own hands (A = nothing leaves, nobody can switch it off; F = the
vendor's cloud sees the household and can end the product).

| Dimension | Home Dome P1 | Firewalla (Purple SE / Gold SE) | Fing (app + Premium/Agent) | Pi-hole v6 | AdGuard Home | NextDNS | Router suites (eero Plus / NETGEAR Armor / ASUS AiProtection / TP-Link HomeShield) |
|---|---|---|---|---|---|---|---|
| Traffic visibility | ○ DNS metadata only | ● Inline flows, IDS/IPS, per-device destinations, uploads | ◐ Device presence & scans; no traffic content/flows | ○ DNS metadata only | ○ DNS metadata only | ○ DNS metadata only (but centralised) | ◐ Flows/threat events at the gateway, depth varies |
| Blocking power | ○ 112 static entries | ● Reputation + signatures + behaviour, auto-updated | ○ Not a traffic blocker (can block devices via Desktop) | ● Same public lists as everyone; gravity updates | ● Same lists + built-in parental/safe-search | ● 80+ curated lists + threat feeds, auto-updated | ● Vendor threat feeds (Trend Micro / Bitdefender / Avira-class) |
| List/feed maintenance | ○ None — decays daily | ● Vendor-maintained | n/a | ● Scheduled gravity pulls | ● Scheduled pulls | ● Vendor-maintained | ● Vendor-maintained |
| Device identification | ○ IP + hand-typed names | ● Automatic naming, types, groups | ● Best in field — decade-deep brand/model/OS database | ◐ IP/MAC via its DHCP, manual names | ◐ Persistent clients by IP/MAC/ClientID | ◐ Per-device configs/IDs, manual | ● Router sees MAC/DHCP directly; vendor databases |
| New-device detection | ◐ First DNS question from unknown IP; one alert | ● Joins the network → alarm; Gold can quarantine | ● Premium + Agent/Desktop: join alerts, timeline | ○ Not a feature | ○ Not a feature | ○ Not a feature | ● Most alert on new joins |
| Alert quality / speed | ◐ Plain language, ~30–60 s for guardian death; but file-on-a-box unless webhook set | ● Push alarms in the app, actionable | ● Push/email on Premium | ○ Logs, no alerting | ○ Logs, no alerting | ◐ Dashboard/email reports; no real-time push story | ● App push |
| Reporting | ● Spoken weekly narrative with verdict + own-failure admission | ◐ Rich app dashboards & alarm history — for people who read dashboards | ◐ Timeline/inventory views | ○ Query logs & charts for engineers | ◐ Friendlier dashboard, still a dashboard | ● Readable web analytics, per-device stats | ◐ App activity views, varies by brand |
| Privacy architecture | ● Local only; no account/cloud; code auditable in an afternoon | ◐ Flows stay on box, app E2E-encrypted — but cloud stores device names in cleartext, device types, MAC OUIs, email, box IP (vendor's own design doc) | ○ Device recognition is a server-side lookup; MACs/inventory go to Fing's cloud; account-based | ● Local; open source; list pulls are the main egress | ● Local; open source; company-backed | ○ All query metadata goes to NextDNS cloud by design (retention/region configurable, can disable logs) | ○ Cloud account required (eero/TP-Link/NETGEAR); ASUS local UI but Trend Micro cloud lookups; TP-Link sends MAC/hostnames to Fing for recognition |
| Platform / hardware | ◐ Any Linux box/Pi + Python; manual install; router surgery required | ○ $299 / ~$549–559 dedicated box + phone app | ◐ Software; always-on monitoring needs a Pi/NAS/desktop agent | ◐ Pi/Linux/Docker; manual install | ● One binary, many OSes, setup wizard | ● Nothing to install — a setting; apps/CLI optional | ○ Locked to that brand's routers |
| Cost | ● $0, no subscription | ◐ One-time hardware, no subscription | ○ Premium $8.99/mo or $79.99/yr (web pricing) | ● $0 | ● $0 | ● Free to 300k queries/mo; Pro $1.99/mo | ○ Mostly $36–150/yr (ASUS the exception: $0) |
| Maintenance burden | ○ Highest in field: hand-edited lists, manual updates, cron DIY, no UI | ● App updates, vendor feeds | ● Vendor-run | ◐ Gravity schedule, web UI, community | ● Web UI, auto list updates | ● None — vendor runs it | ● Vendor-run firmware/feeds |
| Failure behaviour | ◐ Loud by design + watchdog + report names downtime; but single box is a single point of failure | ◐ Box inline: death can disrupt network; alarms report health | ◐ Monitor dies → monitoring stops; network unaffected | ○ Pi dies → house DNS dies (same shape as ours, minus the watchdog) | ○ Same DNS-death shape, minus watchdog | ◐ Cloud dies/quota ends → keeps resolving **unfiltered, silently** (free tier past 300k) | ◐ Router death is total anyway; subscription lapse quietly removes the protection layer |
| **Owner's-law grade** | **A−** | **B** | **D** | **A−** | **A−** | **D+** | **C− range** (ASUS C+, eero/NETGEAR/TP-Link C− to D+) |

### Firewalla — the benchmark, and the closest rival on doctrine
Purple SE $299, Gold SE ~$549–559 (vendor guide checked Dec 2026), no
subscription for any physical product. It is simply a much bigger instrument:
inline firewall with IDS/IPS ("Active Protect"), per-device flows, behavioural
alarms, quarantine, VPN server, parental rules — a decade of product on dedicated
hardware. On the owner's law it is the best of the commercial field: detailed
flow data stays on the box and the app channel is end-to-end encrypted with keys
the company doesn't hold. But it is not lockdown-clean: Firewalla's own privacy
design document says its cloud stores **device names in cleartext**, device
types, the OUI half of MAC addresses, the registrant's email, and the box's IP
address, on AWS in the US, and notifications ride that cloud. There is no
evidence Firewalla can or would remotely brick a box — the no-subscription model
removes the usual lever — so it scores B, not lower. **Verdict: Firewalla beats
Home Dome on almost every capability axis today. Home Dome beats Firewalla on
exactly three: price ($0 vs. $299+), auditability (open stdlib vs. closed app
and cloud), and the law (nothing leaves; Firewalla leaks metadata by design).**

### Fing — the device-identification moat, priced in privacy
Fing is a scanner/monitor, not a filter: it will not stop a phishing domain, but
it can name nearly anything that joins a network. Its recognition database —
built from a decade-plus of scans, 450,000+ device models per the prior
research — returns brand, model, and OS from a MAC address. That database **is**
the product, and it is server-side: recognition lookups send device MAC
addresses to Fing's cloud, account sync keeps the household's inventory on
Fing's servers, and continuous monitoring (join alerts, timeline, auto-block)
requires Premium ($8.99/mo / $79.99/yr at fing.com) plus an always-on Desktop,
Agent, or the discontinued Fingbox. **The moat is real and it is big: Home Dome
has zero automatic identification — a name exists only if a human typed it.**
Fing's database represents ~15 years of crowdsourced scans; no local project
replicates it, and under the owner's law none should try the same way (the
database exists *because* households' device data left households). The honest
competitive answer is a smaller, local fingerprint (OUI vendor + DHCP hostname +
mDNS/SSDP announcements, with confidence labels), accepting "a Samsung device,
probably a TV" where Fing says the exact model. **Verdict: Fing wins identity,
loses the law outright (D), and doesn't block anything.**

### Pi-hole v6 — the same door, a decade of gravity
Pi-hole is Home Dome's closest technical relative: local DNS sinkhole, open
source, $0, household data stays home. It beats Phase 1 on almost every
engineering axis: the default StevenBlack list alone carried **80,609 domains**
in a Dec 3, 2026 third-party test, gravity keeps subscribed lists updated on a
schedule, v6 has a real web UI, REST API, DHCP server, groups, regex rules, and
a huge community. It has no new-device alerting, no watchdog, no plain-language
reporting — its answer to "what happened?" is a query log. Its failure shape is
ours without the honesty layer: the Pi dies, the house's DNS dies, and nothing
says so. Owner's law: A− — local and open; the deductions are the same class as
ours (list/update traffic leaves, larger attack surface via the web UI).
**Verdict: as a DNS filter, Pi-hole is strictly stronger than Home Dome today.
Home Dome's entire reason to exist next to it is the layer Pi-hole never built:
alerts, a watchdog, and a report a parent can hear.**

### AdGuard Home — Pi-hole's shape with the polish finished
One Go binary, setup wizard, per-client rules, parental controls and forced
safe search as toggles, encrypted DNS (DoH/DoT/DoQ/DNSCrypt) built in both
directions, scheduled list updates; its default AdGuard DNS filter carried
**194,772 rules** in a Nov 25, 2026 third-party side-by-side. Everything said
about Pi-hole applies, plus: it closes two of our real gaps (encrypted upstream,
per-service parental controls) out of the box. It still has no new-device
alerting, no watchdog, no spoken report. Owner's law: A− (local, open source;
company-backed, and update checks/list pulls are ordinary egress). **Verdict:
the strongest free DNS rival. If a household wants only blocking, AdGuard Home
is the honest recommendation today; Home Dome must win on awareness and
explanation, not on filtering.**

### NextDNS — the strongest cloud rival, and the law's clearest counterexample
NextDNS is genuinely excellent at the DNS layer: 80+ curated blocklists plus
threat-intelligence toggles (Safe Browsing, cryptojacking, DNS-rebinding,
typosquatting, newly-registered and parked domains, DGA), per-device analytics
in a readable dashboard, free to 300,000 queries/month, Pro $1.99/mo. Two facts
decide its place in this audit. First, **every query a household makes is
processed on NextDNS's cloud** — logs are configurable (retention from one hour
to two years or off; storage in US/EU/UK/Switzerland), which softens but does
not change the architecture: the household's metadata lives in someone else's
building, under someone else's subpoena address and business fate. Second, its
signature failure is the one Home Dome was built to refuse: past the free
quota, NextDNS **keeps resolving but silently stops filtering and logging** —
protection ends without the household noticing. Owner's law: D+ (the "+" for
real retention controls and easy exit). **Verdict: NextDNS wins on blocking
breadth, zero install, and analytics polish. It is the anti-Home-Dome on the
only axis the owner made law.**

### Router-native suites — protection that arrives pre-installed, on the vendor's terms
eero Plus ($9.99/mo / $99.99/yr), NETGEAR Armor ($99.99/yr; Armor Plus
$149.99), TP-Link HomeShield (now split: Security+ $4.99/mo / $35.99/yr,
Advanced Parental Controls $2.99/mo / $17.99/yr), ASUS AiProtection ($0,
powered by Trend Micro, free for the router's life). Their structural advantage
is enormous: the router already sees MAC addresses, DHCP, and all flows, setup
is an app toggle, and feeds are vendor-maintained. Their structural price is
the same across the shelf: a cloud account manages the home's network (eero is
unusable without Amazon's cloud; TP-Link's own privacy policy describes sending
MAC addresses and hostnames **to Fing** for device recognition and, for some
features, traffic data to TP-Link's cloud; ASUS's AiProtection explicitly
"leverages cloud data centers from Trend Micro"), the features can be
re-priced, re-tiered, or retired at the vendor's convenience (TP-Link has
already re-split HomeShield's tiers once), and when the subscription lapses
the protection quietly lapses with it. ASUS scores best of the four (C+) —
free forever and a local web UI — but its threat lookups still leave the house.
**Verdict: the suites win on convenience and gateway visibility. They are the
mainstream answer, and they are exactly the "somebody else's computer guards
your home" arrangement the owner's law rejects.**

### The ghosts — CUJO and Bitdefender BOX
CUJO: discontinued Sep 29, 2020; end of life **Mar 1, 2021**; cloud-dependent,
so the box stopped protecting — the category's defining brick. Bitdefender BOX
v1: end of life **July 1, 2021** (vendor notice); it kept its router features
and last-downloaded signatures but receives no firmware or security updates,
and new BOX units are no longer sold. The lesson is not that these companies
were villains; it's that **a household's protection had a landlord**, and the
landlord moved out. Every cloud and subscription rival above carries a smaller
version of the same clause. Home Dome's architecture — open code, local data,
no server of ours in the loop — is the only entry in this audit where that
clause is absent by construction rather than by promise.

---

## 2. WHERE WE'RE WINNING — only what the evidence supports

1. **The owner's law, outright.** Home Dome is the only product in this field
   where the maker *cannot* see the household (no account, no telemetry, no
   cloud, no update channel — proven by a socket-guard test, not asserted in a
   privacy policy), *cannot* re-price it, and *cannot* switch it off. Firewalla
   is second and still stores household device names in cleartext in a US
   cloud. Everyone else is a tenant arrangement. This is not a marketing edge;
   it is an architectural fact, and it is the product.
2. **No remote death.** If every person behind Home Dome vanished tomorrow, an
   installed copy keeps working forever. CUJO is the counterexample, Bitdefender
   BOX the warning, NextDNS's silent quota the mild modern form. Open MIT code
   on commodity hardware the household owns is the strongest failure-of-vendor
   guarantee in the field.
3. **The spoken report.** No rival in this audit produces a weekly narrative
   written to be read aloud in under two minutes — totals in sentences, the
   loudest blocked caller named, a children's section, new arrivals, the
   guardian's own downtime confessed, and a one-line verdict. Rivals produce
   dashboards, logs, and alarm feeds — more data, in a form the non-technical
   (and the blind) owner cannot use. Caveat, honestly: the *format* is the win.
   With only 23 company descriptions, too many lines still say "a data broker"
   where a rival's database could name the company. The win is real but thin
   until Gap 7 closes.
4. **Failure honesty.** The watchdog + report combination — death detected in
   ~a minute, alerted, restart attempted, recovery announced, and the outage
   permanently named in the weekly report — has no equivalent in the field.
   Pi-hole/AdGuard Home die silently; NextDNS fails open silently past quota;
   subscription suites lapse silently. "A dead week is never dressed up as a
   quiet week" is a feature nobody else ships.
5. **Cost and hardware freedom.** $0, no subscription, runs on hardware the
   household already owns, uninstall leaves nothing behind. Firewalla is
   $299+; the router suites rent protection back at $36–150/yr; Fing rents
   monitoring at ~$80–108/yr. (NextDNS's free tier is the one cheaper-or-equal
   rival — and it is the cloud counterexample above.)
6. **Auditability and attack surface.** ~1,750 lines of standard-library
   Python, no web interface, no admin panel, no remote login — the guardian
   binds port 53 and nothing else. A competent reader can audit the whole
   system in an afternoon, which is the only basis on which "we don't touch
   anything" can be *checked* rather than believed. Every rival asks for trust
   in closed code, a cloud, or both. (The other edge of this sword is Gap 6:
   hand-rolled also means hand-maintained.)
7. **Data minimisation inside the home.** Even locally, Home Dome records less
   than flow-based rivals: names asked about, never payloads, destinations'
   content, or byte histories. If the box is ever seized, stolen, or subpoenaed,
   there is simply less diary to read. (Gap 8 is about how long that diary is
   currently kept.)

Not claimed, because the evidence doesn't support them: blocking effectiveness,
device identification, detection breadth, ease of installation, alert reach.
On today's evidence we lose all five. See below.

---

## 3. WHERE WE'RE MISSING — ranked gaps

Severity: **Critical** = the product doesn't do its core job without it ·
**High** = a rival's headline capability we lack · **Medium** = real harm or
friction, survivable for now.

### Gap 1 — CRITICAL — Blocklist coverage and freshness
Our entire policy is **112 static entries that never update.** The field's
*floor*: Pi-hole's single default list held 80,609 domains in Dec 2026 testing
(~**720×** our total); AdGuard Home's default filter held 194,772 rules;
ordinary curated stacks run 200,000–600,000+ entries (OISD Big ~213–220k,
HaGeZi Pro ~220–246k, combined Firebog stacks ~609k in the same tests) — roughly
**2,000× to 5,000×** our coverage, refreshed daily. Rule counts aren't efficacy
(a small, precise list breaks less), but at 112 entries we are not "small and
precise"; we are a demonstration. Worse, with no update path, coverage *decays*
from the day of install as trackers rotate domains. **This is the single
largest gap in the product.**
*Closing it:* a local list engine — bundled curated snapshot at install
(OISD/HaGeZi-class, ≥200k entries), allowlist-with-precedence, dedupe, and an
update mechanism designed around the law: owner-scheduled pulls from
owner-chosen public list URLs (the only new egress, carrying no household
data), **or** signed offline update bundles applied from USB. Rollback on a
bad list. This is new work, and it gates release.

### Gap 2 — CRITICAL — Bypass resistance
Phase 1 guards one door in a house with several. Devices or apps using their
own encrypted DNS (DoH/DoT) walk around the guardian entirely; the guardian
serves **IPv4 only**, so IPv6 DNS bypasses it; it has no DHCP server of its
own, so coverage depends on router configuration it cannot verify; and if the
router relays DNS, every device collapses into the router's IP and per-device
policy and reporting silently degrade. No rival DNS product fully solves
bypass either (Pi-hole/AdGuard Home share most of it), but they ship DHCP,
IPv6, and encrypted transports that narrow it.
*Closing it:* IPv6 listener; optional built-in DHCP (the AdGuard Home/Pi-hole
pattern); DoT upstream and DoH/DoT downstream options; a setup-time preflight
that *tests* for router-relay collapse and IPv6 leakage and says so in plain
language; known-DoH-endpoint policy (block or allow, household's choice).
Split: preflight + IPv6 + encrypted upstream in Phase 1.5; DHCP and bypass
*detection* (seeing the device that never asks) belongs to Phase 2.

### Gap 3 — HIGH — Visibility ceiling: DNS is one sense, and the rivals have five
Home Dome cannot see: a camera streaming to an *allowed* domain, a device
contacting raw IPs, port scans, lateral movement between devices, abnormal
upload volumes, or anything on the LAN that doesn't resolve a name. Firewalla
sees flows inline and acts on them (IPS, quarantine); router suites sit on the
gateway itself. This is the difference between "we stopped the calls we
recognise" and "we noticed the camera behaving strangely."
*Closing it:* Phase 2 as scoped — the passive LAN watcher (ARP/DHCP/mDNS/SSDP/
UPnP observation, destination-IP and flow *metadata* where the deployment
topology allows), plus the indoor canary. The law draws the line inside this
gap: metadata and behaviour, never content inspection. We will never match
Firewalla's IPS; we can match its *awareness* for the events a household
actually cares about.

### Gap 4 — HIGH — Device identification: Fing's moat, sized
We identify devices by an IP address and a name a human typed. Fing identifies
by MAC against a decade-deep, crowdsourced database of 450,000+ models and
returns brand, model, and OS automatically; Firewalla and the router suites
identify automatically too. Our failure mode compounds it: randomised MACs and
DHCP churn change IPs, so real devices get greeted as strangers (safe, but
noisy), and a stranger who never asks DNS is invisible. Quantified honestly:
automatic-identification capability today is **0%** — every name in every
report is manual data entry, and the install burden (DHCP reservations for
every device) is the highest in the field.
*Closing it:* Phase 2 — local-only fingerprinting: OUI vendor lookup from a
bundled offline table, DHCP hostname, mDNS/SSDP/UPnP announcements, first-week
"introduce your devices" guided naming in the report itself, and confidence
labels ("a Samsung device, probably the TV") instead of fake precision. We
will not match Fing's model-level accuracy without becoming Fing (a cloud
database fed by households). We don't need to: the report needs names a family
recognises, and families name their own devices better than databases do —
if the tool makes naming effortless.

### Gap 5 — HIGH — Alert reach and response
Our alerts are a text file on a Pi in a cupboard, plus an optional webhook
almost no household will configure. Rivals push to a phone in seconds and let
the owner *act* — Firewalla quarantines the stranger, Fing Premium auto-blocks
unknown devices, router apps pause a device. We detect one class of event
(new IP asking questions) and one failure (guardian death), and the household
may read about either on Sunday.
*Closing it:* owner-chosen delivery through channels the household controls
(its own email/SMTP, a self-hosted or household-account ntfy, the existing
webhook), with the law printed on the choice: a third-party push service sees
alert text, so the default stays local. Response actions (pause/quarantine)
require router control and belong to Phase 2's later half — do not promise
them before the mechanism exists.

### Gap 6 — HIGH — Resolver maturity and security maintenance
Hand-rolled is auditable; it is also ours to keep safe. Missing today: DNS
cache (every allowed question is forwarded — latency and upstream load),
DNSSEC validation, encrypted upstream transport (the shipped default sends
the household's query names **in plaintext to 9.9.9.9** — Quad9 is a
reputable, privacy-committed resolver, but the installer never surfaces this
choice, and "nothing leaves the home" is not quite true of the names
themselves), bounded concurrency, and any fuzz/regression testing beyond the
31-check suite. Pi-hole (dnsmasq/FTL lineage) and AdGuard Home (Go, public
security history) carry years of hardening we have not earned yet. And the
no-update-checks rail cuts both ways: nothing can be switched off remotely,
and nothing gets *patched* remotely either — security maintenance is the
household's chore, forever.
*Closing it:* Phase 1.5 — TTL-respecting cache, DoT upstream option with the
upstream choice asked aloud at install (including a local-recursion option
via a bundled validating resolver path), DNSSEC validation, thread bounds,
and a DNS fuzzer in the self-test. Publish a written update story (manual,
verified, offline-capable) so "no phone-home" doesn't quietly mean "no fixes."

### Gap 7 — MEDIUM — The report knows too few names
The signature feature explains the world through **23 descriptions**. The
fixture week's report is eloquent because the fixture was written around
those 23. A real week's top blocked domains will mostly fall back to "a
tracker" / "a data broker" — true and useless. Rivals' analytics name
companies because their vendors maintain attribution data.
*Closing it:* a bundled, locally stored company/domain attribution pack
shipped and refreshed with the Gap 1 list engine (same update channel, same
law), targeting plain-language coverage of the few hundred domains that
dominate real household traffic; week-over-week trend lines ("the TV's
broker calls doubled") in the report. No cloud lookup per domain — that
would break the law for a sentence.

### Gap 8 — MEDIUM — The diary never ends, and the box can drown in it
The query log grows forever: no retention setting, no pruning, no aggregation.
Three harms: a privacy harm (a year of household habits is a richer diary than
any household chose to keep — the law says the data is theirs; it should also
say it *expires*), a reliability harm (a full disk kills the guardian — a
failure mode the watchdog would report but the report might not survive), and
a performance harm on Pi-class SD cards.
*Closing it:* Phase 1.5 — configurable retention with a sane default
(e.g. 8 weeks of detail, then weekly aggregates only), automatic pruning
covered by self-test, disk-watermark alerting through the existing watchdog.

### Gap 9 — MEDIUM — Whole-box death is silent, and the house goes dark with it
The watchdog shares the guardian's machine, power supply, and network. If the
Pi itself dies, nobody is told, and if the guardian was the only DNS, the
house is offline until someone diagnoses a dead Pi. Firewalla households face
the inline version of this; NextDNS households face none of it (the cloud
doesn't die with the house). Our current mitigations are systemd restarts
(process death only) and documentation.
*Closing it:* a local dead-man's switch — a second household device (router,
NAS, a phone on the LAN) that notices the guardian's silence, or an
*optional, explicitly-consented* external heartbeat where the only thing that
leaves the home is "alive" pings to a service the household chooses, labelled
in the installer as the one deliberate exception. Plus a guided resilience
choice at install: second local guardian, or documented router fallback with
its filtering cost stated (DEPLOY.md already states it; the installer should
make the household *choose*, not discover).

### Gap 10 — MEDIUM — Parental-control depth
Beyond category lists and the kid-device extras (social + gambling), we have
no schedules, no bedtime windows, no forced SafeSearch/YouTube Restricted
Mode, no per-service blocking (TikTok the service vs. tiktok.com the domain),
no time budgets. NextDNS, AdGuard Home, and every router suite ship most of
these as toggles.
*Closing it:* Phase 1.5/2 — SafeSearch and restricted-mode enforcement are
DNS-native (CNAME forcing) and cheap; schedules belong with Phase 2's device
presence data. Keep the plain-category model; do not grow a dashboard.

### Gap 11 — MEDIUM — Install and upkeep burden is the field's highest
Copy a folder, run a terminal installer, edit JSON to name devices, reserve
DHCP addresses per device, install systemd units by hand, add your own cron
line, merge your own list updates. NextDNS is a settings change; Firewalla is
an app; the suites are a toggle. The Iron Dome research named this exact gap
— *running is easy; installing is where civilians fall off* — and Phase 1
has not closed it yet.
*Closing it:* installer grows up (Phase 1.5): systemd + report schedule set
up automatically, port-53 conflict preflight, router-relay and IPv6 checks
(Gap 2), first-week naming flow (Gap 4). The target is the Iron Dome standard:
one command, three questions, everything else detected and disclosed.

### Deliberately not gaps
No cloud dashboard, no remote management, no content inspection, no
behavioural advertising-grade analytics, no app. Each absence is the law
working, and "closing" any of them would lose the only axis we win outright.
The build order below adds capability *inside* the rails or not at all.

---

## 4. The owner's law — scored, including against ourselves

| Product | What leaves the home | Who can end it | Grade |
|---|---|---|---|
| **Home Dome P1** | Allowed DNS names → the household's chosen upstream (default Quad9, plaintext — see tightening 1); alerts → only where the household points them | Nobody. Open code, local data, no server of ours exists | **A−** |
| Pi-hole / AdGuard Home | List/update fetches; nothing else by design | Nobody (open source, local) | **A−** |
| Firewalla | Device names (cleartext), device types, MAC OUIs, account email, box IP → Firewalla cloud (AWS US); flow detail stays local, app E2E-encrypted | No subscription lever; company could degrade cloud features, core box is the household's | **B** |
| ASUS AiProtection | Threat/reputation lookups → Trend Micro cloud data centres | Free-for-life, but the feed is ASUS/Trend Micro's to retire | **C+** |
| eero Plus / NETGEAR Armor / TP-Link HomeShield | Cloud account manages the network; device metadata to Amazon/NETGEAR/TP-Link; TP-Link sends MACs + hostnames to Fing for recognition; some TP-Link features upload traffic data for reports | Vendor — subscription lapse or re-tiering removes protection (TP-Link has already re-tiered once) | **C− to D+** |
| NextDNS | **All** DNS query metadata → NextDNS cloud (retention/region configurable; logs can be disabled, which also disables its analytics value) | Vendor — account/service; free tier already degrades silently past quota | **D+** |
| Fing | Device MACs and network inventory → Fing cloud for recognition/sync; account required for the ecosystem | Vendor — Premium lapse ends monitoring; Fingbox already discontinued once | **D** |
| Bitdefender BOX | Cloud-managed, subscription | Vendor — did: EOL July 1, 2021; signatures frozen, no fixes | **D−** |
| CUJO | Cloud-dependent by design | Vendor — did: EOL Mar 1, 2021; protection stopped | **F** |

### Tightening Home Dome against its own law (we are A−, not A)
1. **The upstream is a leak we don't disclose loudly enough.** Query names
   leave, in plaintext, to a default resolver the installer never asks about.
   Fix: the installer asks the upstream question in plain language ("who
   answers the questions we allow through?"), offers encrypted transport
   (DoT) and a local-recursion path, and the report names the upstream once.
   The maker still touches nothing — but the household should *know* its
   names have a recipient.
2. **Retention is a law issue, not just a disk issue** (Gap 8). Data that is
   the household's should also be *brief* by default. Ship the expiry.
3. **The webhook is a loaded default.** If a household points alerts at a
   third-party service, alert text (device names, failure times — a sketch
   of occupancy) leaves. Keep the capability; label it at the moment of
   choice, in the installer, in one sentence.
4. **Phase 3 must be redesigned before it is built.** The co-op sketch in the
   earlier research (households share sightings) is lawful only if nothing
   flows *to us* and nothing identifies a household: household-published,
   pull-based, signed public lists of bad domains — a library, not a
   platform. Any design with a central server receiving household sightings
   fails the law no matter how anonymised, because the server would be ours
   and we would be touching it. Build the library; never build the platform.
5. **List updates (Gap 1) must carry no household fingerprint:** plain public
   file fetches on the household's schedule, or offline bundles. No API keys,
   no per-install identifiers, no update telemetry — the fetch should be
   indistinguishable from anyone else's.

---

## 5. The build order — making it "another valuable piece, and intricate"

Sequenced so each stage is releasable on its own and the release gate comes
last. Nothing here requires breaking the law; two items (1.5c, 2.5) require
the household's informed choice, and are labelled as such.

**Phase 1.5 — "A guardian worth trusting" (before anything else; this is the
release-blocking work)**
1. **List engine** (Gap 1): bundled curated snapshot ≥200k entries, allowlist
   precedence, dedupe, rollback; owner-scheduled public-list pulls *or*
   offline bundles; self-test proves a bad list can't take the guardian down.
2. **Resolver hardening** (Gaps 2, 6): IPv6 serving, TTL cache, DoT upstream
   with the upstream question asked aloud at install, DNSSEC validation,
   bounded threads, DNS fuzz cases in the self-test.
3. **Retention & disk safety** (Gap 8): default 8-week detail retention,
   aggregates after, pruning tested, disk-watermark alerts.
4. **Installer grows up** (Gaps 2, 9, 11): automatic systemd + report
   schedule, port-53/IPv6/router-relay preflight with plain-language
   results, the resilience choice (second guardian vs. documented fallback)
   made deliberately, the webhook sentence (tightening 3).
5. **Attribution pack v1** (Gap 7): bundled plain-language company map for
   the few hundred domains that dominate real traffic, refreshed with the
   list engine; trend lines in the report.
6. **Parental basics** (Gap 10): SafeSearch / restricted-mode enforcement.

**Phase 2 — "Eyes in the house" (the intricate piece)**
7. **Passive LAN watcher:** ARP/DHCP/mDNS/SSDP/UPnP observation; local OUI
   vendor table; confidence-labelled device naming; the first-week
   introduction flow in the weekly report (Gap 4).
8. **Bypass and presence detection:** devices that never ask the guardian,
   known-DoH talkers, "present but silent" devices — reported, never
   interrogated (Gap 2's second half).
9. **Alert delivery the household controls** (Gap 5): local-first channels,
   escalation for guardian-down, delivery self-test.
10. **The indoor canary:** a decoy device profile on the LAN that nothing
    legitimate touches — Iron Dome's signature, indoors. Any interaction is
    a high-severity, plain-language alert.
11. **Dead-man's switch** (Gap 9): second-device local watcher first;
    optional external heartbeat only behind the installer's explicit
    one-sentence disclosure.

**Phase 3 — "A library, not a platform" (the law-shaped network effect)**
12. **Household-published sighting lists:** households that opt in publish
    signed lists of bad domains they stopped; other households' guardians
    pull them like any public list. No central server, no accounts, no
    sighting ever travels with a household's name on it. If a design sketch
    grows a server, it has failed the law — start the sketch over.

**Release gate (all must be true before Home Dome goes public):**
- List coverage within sight of the field's floor (≥200k curated entries +
  a working, lawful update path) and a published false-positive fix story.
- Bypass preflight exists and tells the truth about IPv6, relay collapse,
  and encrypted-DNS limits.
- Retention defaults on; the diary expires without being asked.
- A two-week soak on real Pi hardware in a real (consenting) household,
  with the weekly report read by its non-technical owner and understood.
- The self-test suite covers every claim the README makes — the Iron Dome
  standard: if it isn't tested, it isn't claimed.

---

## Sources (checked Dec 25, 2026)

- Firewalla model guide & prices (no subscription; Purple SE $299, Gold SE
  $559): https://help.firewalla.com/hc/en-us/articles/360010465893-Guide-How-to-Choose-between-Different-Firewalla-Security-Gateways
- Firewalla privacy/data-visibility design document (cloud stores device
  names in cleartext, types, OUIs, email, box IP; flows local, app E2E):
  https://help.firewalla.com/hc/en-us/articles/360012760073-Questions-related-to-privacy-and-data-visibility
- Fing FAQ (Premium $8.99/mo, $79.99/yr; Agent/Desktop monitoring; device
  recognition database): https://www.fing.com/faq/
- Fing recognition as a server-side lookup; MAC collection per privacy
  policy: https://hellorecon.com/guides/fing-alternative
- NextDNS pricing/limits (300k free, Pro $1.99/mo), retention & storage
  regions, silent non-filtering fallback past quota:
  https://dnsrobot.net/blog/nextdns-setup and https://capyrate.com/tools/nextdns
- Pi-hole v6 vs AdGuard Home (default list sizes 80,609 / 194,772 in Dec 2026
  testing; features, encrypted DNS): https://igprod.net/adguard-home-vs-pihole
  and https://igprod.net/pihole-blocklists
- Router subscription prices/features (eero Plus $99.99/yr, Armor
  $99.99–149.99/yr, HomeShield tiers, ASUS $0), checked Oct 29, 2026:
  https://www.routerhaus.com/assets/blog/router-subscriptions-compared
- ASUS AiProtection (Trend Micro cloud data centres; IPS; infected-device
  blocking): https://www.asus.com/support/faq/1008719/
- TP-Link privacy policy (MAC/hostname to Fing for recognition; traffic data
  to TP-Link cloud for some report features): https://privacy.tp-link.com/app/Tether/privacy
- Bitdefender BOX v1 end of life, July 1, 2021 (vendor notice):
  https://www.bitdefender.co.uk/consumer/support/answer/88401/
- CUJO end of life Mar 1, 2021 and cloud-dependence; category status table:
  https://cybersec24.com/guides/what-happened-to-cujo-akita-rattrap-smart-firewalls/
- Prior landscape research (graveyard, grades, Firewalla/Fing history):
  `~/workspace/iron-dome/WIFI-PRODUCT-RESEARCH.md`
