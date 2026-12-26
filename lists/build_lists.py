"""Build the bundled curated snapshot in lists/current/.

    python3 lists/build_lists.py

This is a MAINTAINER tool, run at build time (and by anyone who
wants to rebuild the snapshot from the same public sources). It is
never run by an installed guardian, and nothing in an installed
Home Dome ever calls it. It downloads reputable public blocklists,
parses them into plain domain sets, files each domain under exactly
one Home Dome category, and writes:

  lists/current/<category>.txt   one domain per line, sorted
  lists/current/manifest.json    sources, counts, hashes, date
  lists/PROVENANCE.md            the same story in prose

Category mapping, stated honestly (see PROVENANCE.md):
  * StevenBlack's unified hosts, the OISD Big list, and HaGeZi's
    "Multi" are all MIXED advertising / tracking / telemetry lists.
    They are filed under our "ads-trackers" category and the report
    calls them exactly that — ad and tracking networks.
  * HaGeZi's Threat Intelligence Feed (medium tier) plus its "Fake"
    list (fake shops, scam and phishing pages) are filed under
    "malware".
  * HaGeZi's NSFW, Gambling (medium tier) and Social lists map to
    our "adult", "gambling" and "social" categories directly.

A domain claimed by several categories is filed only under the
most serious one (malware > adult > gambling > social >
ads-trackers), so the weekly report never calls a phishing domain
an advert.
"""

import hashlib
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
from listload import DEFAULT_SOURCES, PARSERS, PRECEDENCE  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))
CURRENT = os.path.join(BASE, "current")

# The canonical source table lives in listload.py (DEFAULT_SOURCES)
# so the shipped snapshot and owner-scheduled updates are built
# from exactly the same public files. Notes for the provenance
# page, by source name:
SOURCE_NOTES = {
    "StevenBlack unified hosts":
        "Aggregated ad, tracking and malware hosts from many "
        "curated sources, maintained by Steven Black and "
        "contributors.",
    "OISD Big":
        "OISD Big — 'Block. Don't break.' Advertising, tracking, "
        "telemetry and malware domains, compiled from many lists "
        "with an emphasis on not breaking legitimate sites.",
    "HaGeZi Multi (only-domains form)":
        "HaGeZi Multi — ads, tracking, telemetry and other "
        "unwanted callers, normalised from many sources.",
    "HaGeZi Threat Intelligence Feed, medium (only-domains form)":
        "HaGeZi TIF medium — malware, phishing, scam, ransomware "
        "and cryptojacking domains from threat intelligence "
        "feeds. The medium tier is the maintainer's middle "
        "setting; the full feed is several times larger.",
    "HaGeZi Fake (only-domains form)":
        "HaGeZi Fake — fake shops, fake news and scam domains. "
        "Filed under malware: a fake shop is a phishing page "
        "with a till.",
    "HaGeZi NSFW (only-domains form)":
        "HaGeZi NSFW — adult-content domains.",
    "HaGeZi Gambling, medium (only-domains form)":
        "HaGeZi Gambling medium tier — gambling and betting "
        "domains.",
    "HaGeZi Social (only-domains form)":
        "HaGeZi Social — social-network domains.",
}
SOURCES = [dict(source, note=SOURCE_NOTES[source["name"]])
           for source in DEFAULT_SOURCES]


def fetch(url):
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read().decode("utf-8", "replace")


def main():
    by_category = {cat: set() for cat in PRECEDENCE}
    source_records = []
    for source in SOURCES:
        print(f"Fetching {source['name']} ...", flush=True)
        text = fetch(source["url"])
        names = PARSERS[source["format"]](text)
        before = len(by_category[source["category"]])
        by_category[source["category"]] |= names
        record = {
            "name": source["name"],
            "url": source["url"],
            "license": source["license"],
            "note": source["note"],
            "fetched": time.strftime("%Y-%m-%d", time.gmtime()),
            "entries_parsed": len(names),
            "new_domains_contributed": len(
                by_category[source["category"]]) - before,
        }
        source_records.append(record)
        print(f"  parsed {len(names):,} domains, "
              f"{record['new_domains_contributed']:,} new to "
              f"{source['category']}")

    # One home per domain: the most serious category wins.
    claimed = set()
    for category in PRECEDENCE:
        by_category[category] -= claimed
        claimed |= by_category[category]

    os.makedirs(CURRENT, exist_ok=True)
    counts = {}
    hashes = {}
    for category in PRECEDENCE:
        names = sorted(by_category[category])
        counts[category] = len(names)
        payload = ("\n".join(names) + "\n").encode("utf-8")
        with open(os.path.join(CURRENT, category + ".txt"),
                  "wb") as fh:
            fh.write(payload)
        hashes[category] = hashlib.sha256(payload).hexdigest()
    total = sum(counts.values())
    manifest = {
        "format_version": 1,
        "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "builder": "lists/build_lists.py (maintainer tool, run at "
                   "build time — never by an installed guardian)",
        "total_domains": total,
        "categories": counts,
        "sha256": hashes,
        "sources": source_records,
    }
    with open(os.path.join(CURRENT, "manifest.json"), "w",
              encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.write("\n")

    lines = [
        "# Where the bundled lists come from",
        "",
        "The guardian ships with a snapshot of reputable public",
        "blocklists, fetched once at build time and carried as plain",
        "text files in `lists/current/`. The snapshot's date,",
        "sources, entry counts and file hashes are recorded in",
        "`lists/current/manifest.json`; this page is the same story",
        "in prose. The snapshot was assembled by",
        "`lists/build_lists.py`; anyone can re-run it and compare.",
        "",
        f"Snapshot built: {manifest['built']}",
        f"Total unique domains: {total:,}",
        "",
    ]
    for category in PRECEDENCE:
        lines.append(f"- **{category}**: {counts[category]:,} domains")
    lines += ["", "## Sources", ""]
    for record in source_records:
        lines += [
            f"### {record['name']}",
            "",
            f"- Where: {record['url']}",
            f"- Fetched: {record['fetched']}",
            f"- Entries parsed: {record['entries_parsed']:,}",
            f"- License: {record['license']}",
            f"- {record['note']}",
            "",
        ]
    lines += [
        "## The category mapping, honestly",
        "",
        "StevenBlack's unified hosts, OISD Big and HaGeZi Multi are",
        "all *mixed* lists — advertising, tracking, telemetry and",
        "some malware in one bag. Home Dome files them under a",
        "category it calls **ads-trackers**, and the weekly report",
        "describes them in those words (\"ad and tracking",
        "networks\"), never as something more precise than the",
        "sources are. HaGeZi's Threat Intelligence Feed and Fake",
        "lists are filed under **malware**; its NSFW, Gambling",
        "(medium tier) and Social lists map to **adult**,",
        "**gambling** and **social** directly. A domain appearing",
        "in several categories is filed only under the most",
        "serious one, in the order malware, adult, gambling,",
        "social, ads-trackers — so a phishing domain is never",
        "reported as an advert.",
        "",
        "## Licenses",
        "",
        "Home Dome's own code is MIT (see the LICENSE file at the",
        "project root). The bundled list *data* keeps the licenses",
        "of the projects that compiled it: StevenBlack's hosts are",
        "MIT; HaGeZi's lists are published under GPL-3.0; OISD's",
        "lists are free to use with attribution to oisd.nl. The",
        "data files are aggregates of publicly listed domain",
        "names, shipped unmodified in membership (parsed,",
        "deduplicated and sorted, nothing added or renamed). If",
        "you redistribute this project, keep this file with it.",
        "",
        "## Refreshing the snapshot",
        "",
        "Households do not need this tool: an installed guardian",
        "updates through `lists.py` (owner-scheduled pulls of the",
        "same public files, or offline bundles), described in",
        "DEPLOY.md. This builder exists so the *shipped* snapshot",
        "has a reproducible provenance.",
        "",
    ]
    with open(os.path.join(BASE, "PROVENANCE.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print(f"\nTotal unique domains: {total:,}")
    for category in PRECEDENCE:
        print(f"  {category}: {counts[category]:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
