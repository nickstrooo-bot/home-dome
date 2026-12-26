"""Home Dome list loading and management — the offline half.

Everything in this module is local file work: parsing public list
formats, validating a list set, loading it, installing a new set
with the old one kept for rollback, and rolling back. There is no
network code here at all. The one network-capable tool, `lists.py`
(the owner-scheduled update fetcher), imports this module; the
guardian imports only this module.

A "set" is a directory holding one text file per bundled category
(malware.txt, adult.txt, gambling.txt, social.txt,
ads-trackers.txt — one domain per line) plus a manifest.json
recording where the domains came from, when, and the SHA-256 of
each file. The manifest is what makes a set *valid*: if a file is
missing, truncated, or does not match its recorded hash, the set
is rejected whole. A guardian never runs on a half-broken set —
it falls back to the household's own readable lists and says so
(see guardian.py).
"""

import hashlib
import json
import os
import re
import shutil
import time

BUNDLED_CATEGORIES = ["malware", "adult", "gambling", "social",
                      "ads-trackers"]

# When several categories claim a domain, the most serious wins.
PRECEDENCE = ["malware", "adult", "gambling", "social", "ads-trackers"]

_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,63}$")
_SKIP = {"localhost", "broadcasthost", "local", "ip6-localhost",
         "ip6-loopback", "0.0.0.0"}


def valid_domain(name):
    if name in _SKIP or "." not in name:
        return False
    if name.replace(".", "").replace("-", "").isdigit():
        return False  # a bare IP address, not a name
    return bool(_DOMAIN_RE.match(name))


def parse_hosts(text):
    """StevenBlack/Pi-hole style: '0.0.0.0 domain' or bare domains."""
    out = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ("0.0.0.0", "127.0.0.1",
                                            "::", "::1"):
            name = parts[1].lower().rstrip(".")
            if valid_domain(name):
                out.add(name)
        elif len(parts) == 1:
            name = parts[0].lower().rstrip(".")
            if valid_domain(name):
                out.add(name)
    return out


def parse_domains(text):
    """One domain per line (a leading '*.' is stripped)."""
    out = set()
    for line in text.splitlines():
        name = line.strip().lower().rstrip(".")
        if name.startswith("*."):
            name = name[2:]
        if not name or name.startswith("#"):
            continue
        if valid_domain(name):
            out.add(name)
    return out


def parse_abp(text):
    """Adblock-Plus style: only the plain '||domain^' rules."""
    out = set()
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("||") or line.startswith("@@"):
            continue
        body = line[2:]
        for sep in ("^", "/", "$", "*"):
            body = body.split(sep)[0]
        name = body.lower().rstrip(".")
        if valid_domain(name):
            out.add(name)
    return out


PARSERS = {"hosts": parse_hosts, "domains": parse_domains,
           "abp": parse_abp}


def parse_list_text(text):
    """Parse a list in whichever of the three formats it is in."""
    sample = "\n".join(
        line for line in text.splitlines() if line.strip()[:2000])
    if "||" in sample:
        return parse_abp(text)
    for line in sample.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ("0.0.0.0", "127.0.0.1"):
            return parse_hosts(text)
    return parse_domains(text)


# The canonical public sources. lists/build_lists.py uses this same
# table to assemble the shipped snapshot, and lists.py uses it for
# owner-scheduled updates — one table, so an update rebuilds exactly
# what the snapshot was built from. Plain public files: fetching one
# carries no account, no key, and nothing about any household.
DEFAULT_SOURCES = [
    {"name": "StevenBlack unified hosts",
     "url": "https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts",
     "format": "hosts", "category": "ads-trackers",
     "license": "MIT"},
    {"name": "OISD Big",
     "url": "https://big.oisd.nl/",
     "format": "abp", "category": "ads-trackers",
     "license": "Free to use; attribution to oisd.nl"},
    {"name": "HaGeZi Multi (only-domains form)",
     "url": "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/multi-onlydomains.txt",
     "format": "domains", "category": "ads-trackers",
     "license": "GPL-3.0 (list data)"},
    {"name": "HaGeZi Threat Intelligence Feed, medium (only-domains form)",
     "url": "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/tif.medium-onlydomains.txt",
     "format": "domains", "category": "malware",
     "license": "GPL-3.0 (list data)"},
    {"name": "HaGeZi Fake (only-domains form)",
     "url": "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/fake-onlydomains.txt",
     "format": "domains", "category": "malware",
     "license": "GPL-3.0 (list data)"},
    {"name": "HaGeZi NSFW (only-domains form)",
     "url": "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/nsfw-onlydomains.txt",
     "format": "domains", "category": "adult",
     "license": "GPL-3.0 (list data)"},
    {"name": "HaGeZi Gambling, medium (only-domains form)",
     "url": "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/gambling.medium-onlydomains.txt",
     "format": "domains", "category": "gambling",
     "license": "GPL-3.0 (list data)"},
    {"name": "HaGeZi Social (only-domains form)",
     "url": "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/social-onlydomains.txt",
     "format": "domains", "category": "social",
     "license": "GPL-3.0 (list data)"},
]


def sources_from_config(config):
    """The household's configured sources, or the canonical table."""
    configured = (config or {}).get("lists", {}).get("sources")
    if configured:
        return configured
    return DEFAULT_SOURCES


# ------------------------------------------------------------ set handling

def validate_set(directory):
    """Return a list of problems with the set at `directory`.

    An empty list means the set is whole: a manifest is present,
    every category file it names exists, and each file's SHA-256
    matches the manifest.
    """
    problems = []
    manifest_path = os.path.join(directory, "manifest.json")
    if not os.path.isdir(directory):
        return [f"no list set at {directory}"]
    if not os.path.exists(manifest_path):
        return [f"no manifest in {directory}"]
    try:
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError) as exc:
        return [f"manifest unreadable: {exc}"]
    hashes = manifest.get("sha256", {})
    if not hashes:
        problems.append("manifest records no file hashes")
    for category, digest in hashes.items():
        path = os.path.join(directory, category + ".txt")
        if not os.path.exists(path):
            problems.append(f"missing file for category {category}")
            continue
        actual = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                actual.update(chunk)
        if actual.hexdigest() != digest:
            problems.append(
                f"{category}.txt does not match its manifest hash")
    return problems


def load_set(directory):
    """Load a set. Returns (by_category, manifest, problems).

    On any problem the set is rejected whole (by_category is None):
    a guardian must never run on a half-broken set and call it
    protection.
    """
    problems = validate_set(directory)
    if problems:
        return None, None, problems
    with open(os.path.join(directory, "manifest.json"),
              encoding="utf-8") as fh:
        manifest = json.load(fh)
    by_category = {}
    for category in BUNDLED_CATEGORIES:
        path = os.path.join(directory, category + ".txt")
        names = set()
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                names = set(fh.read().split())
        by_category[category] = names
    return by_category, manifest, []


def write_set(directory, by_category, source_records, builder_note):
    """Write a complete set (files + manifest) into `directory`."""
    os.makedirs(directory, exist_ok=True)
    counts = {}
    hashes = {}
    for category in BUNDLED_CATEGORIES:
        names = sorted(by_category.get(category, set()))
        counts[category] = len(names)
        payload = ("\n".join(names) + "\n").encode("utf-8") \
            if names else b""
        with open(os.path.join(directory, category + ".txt"),
                  "wb") as fh:
            fh.write(payload)
        hashes[category] = hashlib.sha256(payload).hexdigest()
    manifest = {
        "format_version": 1,
        "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "builder": builder_note,
        "total_domains": sum(counts.values()),
        "categories": counts,
        "sha256": hashes,
        "sources": source_records,
    }
    with open(os.path.join(directory, "manifest.json"), "w",
              encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return manifest


def apply_precedence(by_category):
    """File each domain under its most serious category only."""
    claimed = set()
    for category in PRECEDENCE:
        names = by_category.get(category, set()) - claimed
        by_category[category] = names
        claimed |= names
    return by_category


def install_set(staging_dir, lists_dir):
    """Rotate staging -> current, keeping the old current as previous.

    Raises ValueError if the staging set is not valid; nothing is
    touched in that case.
    """
    problems = validate_set(staging_dir)
    if problems:
        raise ValueError("refusing to install an invalid set: "
                         + "; ".join(problems))
    current = os.path.join(lists_dir, "current")
    previous = os.path.join(lists_dir, "previous")
    if os.path.isdir(previous):
        shutil.rmtree(previous)
    if os.path.isdir(current):
        os.rename(current, previous)
    os.rename(staging_dir, current)


def rollback(lists_dir):
    """Swap current and previous. Returns False if there is no previous."""
    current = os.path.join(lists_dir, "current")
    previous = os.path.join(lists_dir, "previous")
    if not os.path.isdir(previous):
        return False
    holding = os.path.join(lists_dir, "rollback-holding")
    if os.path.isdir(holding):
        shutil.rmtree(holding)
    if os.path.isdir(current):
        os.rename(current, holding)
    os.rename(previous, current)
    if os.path.isdir(holding):
        os.rename(holding, previous)
    return True


def set_status(lists_dir):
    """(manifest, problems) for the current set, for display."""
    current = os.path.join(lists_dir, "current")
    problems = validate_set(current)
    if problems:
        return None, problems
    with open(os.path.join(current, "manifest.json"),
              encoding="utf-8") as fh:
        return json.load(fh), []
