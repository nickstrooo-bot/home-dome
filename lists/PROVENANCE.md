# Where the bundled lists come from

The guardian ships with a snapshot of reputable public
blocklists, fetched once at build time and carried as plain
text files in `lists/current/`. The snapshot's date,
sources, entry counts and file hashes are recorded in
`lists/current/manifest.json`; this page is the same story
in prose. The snapshot was assembled by
`lists/build_lists.py`; anyone can re-run it and compare.

Snapshot built: 2026-12-26T02:54:34Z
Total unique domains: 1,001,820

- **malware**: 270,860 domains
- **adult**: 314,852 domains
- **gambling**: 115,089 domains
- **social**: 8,245 domains
- **ads-trackers**: 292,774 domains

## Sources

### StevenBlack unified hosts

- Where: https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts
- Fetched: 2026-12-26
- Entries parsed: 91,972
- License: MIT
- Aggregated ad, tracking and malware hosts from many curated sources, maintained by Steven Black and contributors.

### OISD Big

- Where: https://big.oisd.nl/
- Fetched: 2026-12-26
- Entries parsed: 218,240
- License: Free to use; attribution to oisd.nl (see PROVENANCE.md)
- OISD Big — 'Block. Don't break.' Advertising, tracking, telemetry and malware domains, compiled from many lists with an emphasis on not breaking legitimate sites.

### HaGeZi Multi (only-domains form)

- Where: https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/multi-onlydomains.txt
- Fetched: 2026-12-26
- Entries parsed: 198,641
- License: GPL-3.0 (list data; see PROVENANCE.md)
- HaGeZi Multi — ads, tracking, telemetry and other unwanted callers, normalised from many sources.

### HaGeZi Threat Intelligence Feed, medium (only-domains form)

- Where: https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/tif.medium-onlydomains.txt
- Fetched: 2026-12-26
- Entries parsed: 270,825
- License: GPL-3.0 (list data; see PROVENANCE.md)
- HaGeZi TIF medium — malware, phishing, scam, ransomware and cryptojacking domains from threat intelligence feeds. The medium tier is the maintainer's middle setting; the full feed is several times larger.

### HaGeZi Fake (only-domains form)

- Where: https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/fake-onlydomains.txt
- Fetched: 2026-12-26
- Entries parsed: 9,662
- License: GPL-3.0 (list data; see PROVENANCE.md)
- HaGeZi Fake — fake shops, fake news and scam domains. Filed under malware: a fake shop is a phishing page with a till.

### HaGeZi NSFW (only-domains form)

- Where: https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/nsfw-onlydomains.txt
- Fetched: 2026-12-26
- Entries parsed: 315,651
- License: GPL-3.0 (list data; see PROVENANCE.md)
- HaGeZi NSFW — adult-content domains.

### HaGeZi Gambling, medium (only-domains form)

- Where: https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/gambling.medium-onlydomains.txt
- Fetched: 2026-12-26
- Entries parsed: 120,421
- License: GPL-3.0 (list data; see PROVENANCE.md)
- HaGeZi Gambling medium tier — gambling and betting domains.

### HaGeZi Social (only-domains form)

- Where: https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/social-onlydomains.txt
- Fetched: 2026-12-26
- Entries parsed: 8,269
- License: GPL-3.0 (list data; see PROVENANCE.md)
- HaGeZi Social — social-network domains.

## The category mapping, honestly

StevenBlack's unified hosts, OISD Big and HaGeZi Multi are
all *mixed* lists — advertising, tracking, telemetry and
some malware in one bag. Home Dome files them under a
category it calls **ads-trackers**, and the weekly report
describes them in those words ("ad and tracking
networks"), never as something more precise than the
sources are. HaGeZi's Threat Intelligence Feed and Fake
lists are filed under **malware**; its NSFW, Gambling
(medium tier) and Social lists map to **adult**,
**gambling** and **social** directly. A domain appearing
in several categories is filed only under the most
serious one, in the order malware, adult, gambling,
social, ads-trackers — so a phishing domain is never
reported as an advert.

## Licenses

Home Dome's own code is MIT (see the LICENSE file at the
project root). The bundled list *data* keeps the licenses
of the projects that compiled it: StevenBlack's hosts are
MIT; HaGeZi's lists are published under GPL-3.0; OISD's
lists are free to use with attribution to oisd.nl. The
data files are aggregates of publicly listed domain
names, shipped unmodified in membership (parsed,
deduplicated and sorted, nothing added or renamed). If
you redistribute this project, keep this file with it.

## Refreshing the snapshot

Households do not need this tool: an installed guardian
updates through `lists.py` (owner-scheduled pulls of the
same public files, or offline bundles), described in
DEPLOY.md. This builder exists so the *shipped* snapshot
has a reproducible provenance.
