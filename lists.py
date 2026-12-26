"""Home Dome list updates — the one tool that fetches.

    python3 lists.py status            what lists the guardian is using
    python3 lists.py update            fetch fresh lists and install them
    python3 lists.py import PATH       install lists from a file or folder
    python3 lists.py rollback          go back to the previous lists

The law, applied to updates: the guardian itself never fetches
anything. This tool fetches only when the household has turned
scheduled updates on (config: lists.scheduled_update) or runs it
by hand. What it fetches are plain public files — the same files
anyone can download — and the request carries nothing about the
household: no account, no key, no identifier, no telemetry. Just
a file download, indistinguishable from anyone else's.

A fetched or imported set is validated before it is installed:
every category must be present, the total must clear a floor, and
no category may collapse compared with the set it replaces. A set
that fails validation is refused and the current set is left
untouched — a bad list can never take the guardian down. The set
being replaced is kept as `lists/previous/`; `rollback` swaps it
back. Offline households can carry a bundle in on a USB stick and
use `import` — a folder in the same layout as `lists/current/`,
or a single list file with --category.
"""

import argparse
import json
import os
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import listload

BASE = os.path.dirname(os.path.abspath(__file__))
LISTS_DIR = os.path.join(BASE, "lists")

# A replacement set must clear these floors, or it is refused.
MIN_TOTAL_DOMAINS = 100_000
MIN_CATEGORY_FRACTION = 0.5


def fetch_text(url):
    """Download one public file. Nothing about any household is sent:
    no cookies, no account, no per-install identifier — the request
    is a plain file fetch, like anyone else's."""
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read().decode("utf-8", "replace")


def build_set_from_sources(sources, fetch=fetch_text):
    """Fetch and assemble a full set from a source table.

    Returns (by_category, source_records). Raises ValueError if a
    source yields nothing usable.
    """
    by_category = {cat: set() for cat in listload.BUNDLED_CATEGORIES}
    records = []
    for source in sources:
        text = fetch(source["url"])
        parser = listload.PARSERS[source["format"]]
        names = parser(text)
        if not names:
            raise ValueError(
                f"source {source['name']} produced no usable domains")
        by_category[source["category"]] |= names
        records.append({
            "name": source["name"],
            "url": source["url"],
            "license": source.get("license", ""),
            "entries_parsed": len(names),
        })
    return listload.apply_precedence(by_category), records


def validate_replacement(new_by_category, lists_dir,
                         min_total=MIN_TOTAL_DOMAINS):
    """Plain-language problems with a candidate set, or []."""
    problems = []
    total = sum(len(s) for s in new_by_category.values())
    if total < min_total:
        problems.append(
            f"the new set holds only {total:,} domains "
            f"(the floor is {min_total:,})")
    current, current_problems = listload.set_status(lists_dir)
    if current is not None:
        for category, count in current["categories"].items():
            new_count = len(new_by_category.get(category, set()))
            if new_count < count * MIN_CATEGORY_FRACTION:
                problems.append(
                    f"category {category} would collapse from "
                    f"{count:,} to {new_count:,} domains")
    return problems


def do_update(lists_dir=LISTS_DIR, sources=None, fetch=fetch_text,
              min_total=MIN_TOTAL_DOMAINS):
    """Fetch, validate, and install a fresh set. Returns a message."""
    if sources is None:
        with open(os.path.join(BASE, "config.json"),
                  encoding="utf-8") as fh:
            config = json.load(fh)
        sources = listload.sources_from_config(config)
    by_category, records = build_set_from_sources(sources, fetch)
    problems = validate_replacement(by_category, lists_dir,
                                    min_total=min_total)
    if problems:
        raise ValueError("update refused; current lists untouched. "
                         + "; ".join(problems))
    staging = tempfile.mkdtemp(prefix="incoming-", dir=lists_dir)
    try:
        listload.write_set(staging, by_category, records,
                           "lists.py update (owner-scheduled fetch "
                           "of public list files)")
        listload.install_set(staging, lists_dir)
    finally:
        if os.path.isdir(staging):
            import shutil
            shutil.rmtree(staging, ignore_errors=True)
    total = sum(len(s) for s in by_category.values())
    return (f"Installed a fresh set: {total:,} domains. "
            f"The previous set is kept for rollback.")


def do_import(path, category=None, lists_dir=LISTS_DIR,
              min_total=MIN_TOTAL_DOMAINS):
    """Install lists from a local file or folder (the USB path)."""
    by_category = {cat: set() for cat in listload.BUNDLED_CATEGORIES}
    records = []
    if os.path.isdir(path):
        found = False
        for cat in listload.BUNDLED_CATEGORIES:
            candidate = os.path.join(path, cat + ".txt")
            if os.path.exists(candidate):
                found = True
                with open(candidate, encoding="utf-8") as fh:
                    by_category[cat] = listload.parse_list_text(
                        fh.read())
                records.append({"name": f"imported bundle file "
                                         f"{cat}.txt",
                                "url": f"local file: {candidate}",
                                "license": "",
                                "entries_parsed":
                                    len(by_category[cat])})
        if not found:
            raise ValueError(
                "that folder holds no category files "
                "(malware.txt, adult.txt, gambling.txt, social.txt, "
                "ads-trackers.txt)")
    else:
        if category is None:
            raise ValueError(
                "a single file needs --category to say what it is")
        if category not in listload.BUNDLED_CATEGORIES:
            raise ValueError(f"unknown category {category}")
        with open(path, encoding="utf-8") as fh:
            names = listload.parse_list_text(fh.read())
        # A single-file import replaces only its own category and
        # keeps the rest of the current set.
        current, problems = listload.set_status(lists_dir)
        if problems:
            raise ValueError("no valid current set to merge into: "
                             + "; ".join(problems))
        loaded, _, _ = listload.load_set(
            os.path.join(lists_dir, "current"))
        by_category = loaded
        by_category[category] = names
        records.append({"name": f"imported file for {category}",
                        "url": f"local file: {path}",
                        "license": "",
                        "entries_parsed": len(names)})
    by_category = listload.apply_precedence(by_category)
    problems = validate_replacement(by_category, lists_dir,
                                    min_total=min_total)
    if problems:
        raise ValueError("import refused; current lists untouched. "
                         + "; ".join(problems))
    staging = tempfile.mkdtemp(prefix="incoming-", dir=lists_dir)
    try:
        listload.write_set(staging, by_category, records,
                           "lists.py import (offline bundle)")
        listload.install_set(staging, lists_dir)
    finally:
        if os.path.isdir(staging):
            import shutil
            shutil.rmtree(staging, ignore_errors=True)
    total = sum(len(s) for s in by_category.values())
    return (f"Imported and installed: {total:,} domains. "
            f"The previous set is kept for rollback.")


def do_status(lists_dir=LISTS_DIR):
    manifest, problems = listload.set_status(lists_dir)
    if problems:
        return ("The current list set has a problem: "
                + "; ".join(problems)
                + ". The guardian is running on the household's "
                  "own lists until this is fixed.")
    lines = [
        f"Current lists: {manifest['total_domains']:,} domains, "
        f"assembled {manifest['built']} by {manifest['builder']}.",
    ]
    for category in listload.BUNDLED_CATEGORIES:
        lines.append(f"  {category}: "
                     f"{manifest['categories'].get(category, 0):,}")
    previous = os.path.join(lists_dir, "previous")
    lines.append("A previous set is kept for rollback."
                 if os.path.isdir(previous)
                 else "No previous set is kept yet.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Home Dome lists")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("update")
    imp = sub.add_parser("import")
    imp.add_argument("path")
    imp.add_argument("--category", default=None)
    sub.add_parser("rollback")
    args = parser.parse_args()
    try:
        if args.command == "status":
            print(do_status())
        elif args.command == "update":
            print(do_update())
        elif args.command == "import":
            print(do_import(args.path, args.category))
        elif args.command == "rollback":
            if listload.rollback(LISTS_DIR):
                print("Rolled back. The set that was current is "
                      "now the previous set, and the other way "
                      "round.")
            else:
                print("There is no previous set to roll back to.")
    except ValueError as exc:
        print(str(exc))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
