"""Home Dome review card — the install, on one page, in plain words.

The defaults-first path (install.py --defaults, and the SD image's
first boot) does not interrogate the household: it installs with
the standard choices and hands over this card instead. Every choice
the installer made is named here, in words a person can read aloud,
with the one line that changes it. Nothing on the card is locked
in; the card is the opposite of fine print — it is the whole print.

The interactive installer prints the same card at the end, so both
paths leave the household holding the same page.
"""

import os

CARD_NAME = "REVIEW-CARD.txt"

# The upstream presets, described the way the report describes
# them. Kept in step with install.py's UPSTREAM_PRESETS by hand —
# the self-test checks the card against the live config, not
# against this table, so a drift here would be caught there.
_UPSTREAM_WORDS = {
    "dot": "over an encrypted connection (DNS over TLS), so nobody "
           "between this house and {label} can read the names on "
           "the way. {label} itself sees the names it answers — "
           "that is how DNS works, whoever you choose.",
    "udp": "in the clear, the way old-fashioned DNS works — anyone "
           "on the road between this house and {label} could read "
           "the names on the way.",
    "tcp": "in the clear, the way old-fashioned DNS works — anyone "
           "on the road between this house and {label} could read "
           "the names on the way.",
}


def _upstream_paragraph(rcfg):
    label = rcfg.get("upstream_label") or rcfg.get("upstream_dns", "")
    address = rcfg.get("upstream_dns", "")
    transport = rcfg.get("upstream_transport", "udp")
    if address in ("127.0.0.1", "::1"):
        return ("A resolver running on this machine answers them, "
                "so the names never leave the house at all. (You "
                "are running your own resolver — Unbound or a "
                "friend; this card assumes you know its name.)")
    words = _UPSTREAM_WORDS.get(transport, _UPSTREAM_WORDS["udp"])
    return (f"{label} answers them, " + words.format(label=label))


def render_card(config, base_dir):
    """The card, as text. Pure function of the config — testable."""
    household = config.get("household", {}).get("name",
                                               "this household")
    profile = config.get("profile", {}).get("name", "family")
    rcfg = config.get("resolver", {})
    alerts = config.get("alerts", {})
    data_rel = config.get("paths", {}).get("data_dir", "data")
    safesearch = bool(config.get("safesearch", {}).get("enabled",
                                                       False))
    updates = bool(config.get("lists", {}).get("scheduled_update",
                                               False))
    resilience = config.get("resilience", "loud")
    detail_days = int(config.get("retention", {}).get("detail_days",
                                                      56))

    if alerts.get("webhook_url"):
        alerts_line = ("a file on this machine AND the webhook "
                       "address you gave the installer. The webhook "
                       "copy leaves the house and passes through "
                       "whoever runs that service, carrying device "
                       "names and times; the file copy never leaves.")
    else:
        alerts_line = ("a file on this machine only "
                       f"({data_rel}/alerts.txt). Nothing about this "
                       "house is sent anywhere.")
    if profile == "family":
        profile_line = ("family — trackers, advertising, data "
                        "brokers, malware and adult sites are "
                        "stopped for everyone, and the children's "
                        "devices also get social and gambling sites "
                        "stopped.")
    elif profile == "standard":
        profile_line = ("standard — trackers, advertising, data "
                        "brokers and malware are stopped; adult "
                        "sites are not.")
    else:
        profile_line = ("light — only malware and phishing "
                        "addresses are stopped.")
    lines = []
    lines.append("=" * 64)
    lines.append(f"HOME DOME — REVIEW CARD for {household}")
    lines.append("=" * 64)
    lines.append("")
    lines.append("Your guardian was installed with the standard "
                 "choices. Nothing below is locked in. Each choice "
                 "says what was chosen and the one line that changes "
                 "it. Keep this card; it is the whole agreement.")
    lines.append("")
    lines.append("1. WHO ANSWERS THE QUESTIONS WE ALLOW THROUGH")
    lines.append(f"   {_upstream_paragraph(rcfg)}")
    lines.append("   To change it: run  python3 install.py  and "
                 "answer question 4,")
    lines.append("   or edit \"resolver\" in config.json.")
    lines.append("")
    lines.append("2. HOW MUCH IS STOPPED")
    lines.append(f"   Protection profile: {profile_line}")
    lines.append("   To change it: run  python3 install.py  and "
                 "answer question 3,")
    lines.append("   or edit \"profile\" in config.json. Your own "
                 "lists live in blocklists/")
    lines.append("   and always win over the bundled ones; your "
                 "allowlist beats everything.")
    lines.append("")
    lines.append("3. SAFESEARCH FOR THE CHILDREN'S DEVICES")
    if safesearch:
        lines.append("   On. A child's searches are answered with a "
                     "signpost to the search")
        lines.append("   engines' own safe versions (Google "
                     "SafeSearch, YouTube Restricted Mode,")
        lines.append("   Bing strict, DuckDuckGo safe). It flips "
                     "their switches; it cannot see inside")
        lines.append("   a search, and a browser doing its own "
                     "encrypted DNS walks around it.")
    else:
        lines.append("   Off. The switch exists and the children's "
                     "devices can be pointed at the")
        lines.append("   search engines' own safe versions; it is "
                     "off unless you turn it on.")
    lines.append("   To change it: run  python3 install.py  and "
                 "answer question 5,")
    lines.append("   or edit \"safesearch\" in config.json.")
    lines.append("")
    lines.append("4. BLOCKING-LIST UPDATES")
    if updates:
        lines.append("   On, weekly. This machine fetches the same "
                     "public list files anyone can")
        lines.append("   download. The fetch carries nothing about "
                     "this household: no account,")
        lines.append("   no key, no identifier — just a file "
                     "download, like anyone else's.")
    else:
        lines.append("   Off. The lists never fetch themselves. "
                     "Bring fresh ones in by hand:")
        lines.append("   python3 lists.py import <folder> — or "
                     "turn the weekly fetch on.")
    lines.append("   To change it: run  python3 install.py  and "
                 "answer question 6,")
    lines.append("   or edit \"lists\" in config.json. "
                 "python3 lists.py status shows what is")
    lines.append("   running; python3 lists.py rollback restores "
                 "the previous set.")
    lines.append("")
    lines.append("5. IF THIS MACHINE DIES")
    if resilience == "fallback":
        lines.append("   You chose the soft fallback: your router "
                     "also lists an ordinary DNS")
        lines.append("   server, so the house stays online — and "
                     "any question a device sends")
        lines.append("   there is neither filtered nor written "
                     "down. The watchdog still says the")
        lines.append("   guardian is down, at the time and in the "
                     "weekly report.")
    else:
        lines.append("   Loud failure (the standard choice). The "
                     "router points only here, so")
        lines.append("   if this machine dies the house notices at "
                     "once, and the watchdog says")
        lines.append("   why. Protection never silently lapses. "
                     "The honest limit: if the")
        lines.append("   machine itself dies, nothing on it "
                     "survives to send an alert.")
    lines.append("   To change it: run  python3 install.py  and "
                 "answer question 7,")
    lines.append("   or edit \"resilience\" in config.json, and "
                 "match the router to it.")
    lines.append("")
    lines.append("6. ALERTS")
    lines.append(f"   Alerts go to {alerts_line}")
    lines.append("   To change it: run  python3 install.py  and "
                 "answer question 2,")
    lines.append("   or edit \"alerts\" in config.json.")
    lines.append("")
    lines.append("7. THE WEEKLY REPORT AND THE DIARY")
    lines.append(f"   The report is written every Sunday at 7 p.m. "
                 f"to {data_rel}/weekly-report.txt")
    lines.append("   and is written to be read aloud. The detailed "
                 f"log is kept {detail_days} days,")
    lines.append("   then folded into weekly counts (no domains, "
                 "no diary) and deleted.")
    lines.append("   To change it: edit \"retention\" in "
                 "config.json for the diary; the report")
    lines.append("   timer is the home-dome-report.timer systemd "
                 "unit.")
    lines.append("")
    lines.append("ONE GUARDIAN, MANY DOORS")
    lines.append("   This guardian did not have to live on the "
                 "machine it is on. The same")
    lines.append("   guardian — same lists, same report, same "
                 "self-check below — runs from")
    lines.append("   the Raspberry Pi image, on a spare laptop or "
                 "desktop, in a Docker")
    lines.append("   container, or in a virtual machine on a "
                 "computer that is already")
    lines.append("   always on. If this machine is ever replaced, "
                 "the diary and these")
    lines.append("   choices move with the data folder; the "
                 "protection is not tied to one box.")
    lines.append("")
    lines.append("THE ONE JOB THAT IS YOURS")
    lines.append("   Point your router's DNS at this machine's "
                 "address — until then the")
    lines.append("   guardian is on duty but the house is not "
                 "asking it anything. Plain,")
    lines.append("   step-by-step guides for each router family "
                 "are in docs/routers/,")
    lines.append("   including the routers that will not allow "
                 "it and what to do instead.")
    lines.append("")
    lines.append("PROVE IT, ANY TIME")
    lines.append("   python3 selfcheck.py — the guardian answers "
                 "five questions about itself")
    lines.append("   and says the answers out loud, in one short "
                 "paragraph.")
    lines.append("")
    lines.append("REMOVE EVERYTHING")
    lines.append("   python3 install.py --uninstall — then point "
                 "your router's DNS back to")
    lines.append("   what it was. No account to close, nothing to "
                 "cancel, nothing left behind")
    lines.append("   anywhere else. There was never anywhere else.")
    lines.append("")
    return "\n".join(lines)


def write_card(config, base_dir):
    """Write REVIEW-CARD.txt next to the code; return its path."""
    path = os.path.join(base_dir, CARD_NAME)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_card(config, base_dir))
    return path
