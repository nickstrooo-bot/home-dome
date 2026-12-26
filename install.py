"""Home Dome installer — one command, a handful of honest questions.

    python3 install.py

It asks, each with a safe default you can take by pressing enter:

  1. What should the weekly report call your household?
  2. Where should alerts go — a file on this machine, or a webhook
     address you paste in? (Choosing a webhook comes with one
     sentence of honesty about what leaves the house.)
  3. Which protection profile — family, standard, or light?
  4. Who answers the questions we allow through? This is the
     question Phase 1 never asked out loud. Whoever runs the
     upstream resolver sees the names your house asks about — that
     is how DNS works. The choices are encrypted (DNS over TLS) or
     plain, Quad9 or Cloudflare or a resolver on this machine or
     one you name. The default is Quad9, encrypted.
  5. SafeSearch forcing for the children's devices? (Off by
     default; what it can and cannot do is printed with the
     question.)
  6. Blocking-list updates: off, or a weekly fetch of the same
     public files anyone can download — a fetch that carries
     nothing about your household. (Off by default.)
  7. If this machine dies, should the house's internet stop
     loudly, or fall back softly to an unfiltered resolver?
     Both answers are printed with their costs before you choose.

Then it runs a preflight — port, IPv6, the router-relay warning —
in plain language, writes config.json, sets up the systemd units
(report schedule included; list-update timer only if you chose
it), and prints what is left to do by hand.

The defaults-first path skips the interrogation:

    python3 install.py --defaults

It installs with the standard choices — Quad9 over an encrypted
connection (the disclosed default), the family profile, SafeSearch
off and available, list updates off, loud failure — and both paths
end the same way: a one-page REVIEW CARD (REVIEW-CARD.txt, also
printed) naming every choice that was made and the one line that
changes it. The card, not the questions, is the agreement. The SD
image's first boot uses --defaults.

    python3 install.py --card

reprints the card at any time, regenerated from the config as it
stands — if you changed a choice by editing config.json, the card
says what is true now, not what was true on install day. It changes
nothing but the card itself.

Uninstall is the same file the other way round:

    python3 install.py --uninstall

It stops nothing it cannot see, removes the generated data only if
you type yes, and always leaves the code and your edited config
backup behind. Nothing here phones home to ask permission for any
of this. There is no account. There is nothing to sign up for.
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
PROFILES = ("family", "standard", "light")

# The upstream choices, in plain terms. "dot" is DNS over TLS —
# encrypted. Whoever runs the resolver still sees the names it
# answers; encryption protects them on the road, not at the door.
UPSTREAM_PRESETS = {
    "quad9-dot": {
        "label": "Quad9",
        "upstream_dns": "9.9.9.9",
        "upstream_transport": "dot",
        "upstream_port": 53,
        "upstream_tcp_port": 53,
        "upstream_dot_port": 853,
        "upstream_dot_hostname": "dns.quad9.net",
    },
    "quad9-plain": {
        "label": "Quad9",
        "upstream_dns": "9.9.9.9",
        "upstream_transport": "udp",
        "upstream_port": 53,
        "upstream_tcp_port": 53,
        "upstream_dot_port": 853,
        "upstream_dot_hostname": "dns.quad9.net",
    },
    "cloudflare-dot": {
        "label": "Cloudflare",
        "upstream_dns": "1.1.1.1",
        "upstream_transport": "dot",
        "upstream_port": 53,
        "upstream_tcp_port": 53,
        "upstream_dot_port": 853,
        "upstream_dot_hostname": "cloudflare-dns.com",
    },
    "local": {
        "label": "a resolver on this machine",
        "upstream_dns": "127.0.0.1",
        "upstream_transport": "udp",
        "upstream_port": 53,
        "upstream_tcp_port": 53,
        "upstream_dot_port": 853,
        "upstream_dot_hostname": "",
    },
}
UPSTREAM_LETTERS = {"a": "quad9-dot", "b": "quad9-plain",
                    "c": "cloudflare-dot", "d": "local", "e": "custom"}

# The standard choices, for --defaults and the image's first boot.
# Each one is the answer the interactive path recommends, and each
# is named — with its change line — on the review card the install
# leaves behind. Nothing here is a silent egress: the upstream is
# Quad9 over an encrypted connection, printed on the card in plain
# words; updates are off; alerts stay in the house.
DEFAULT_ANSWERS = {
    "alerts": "file",
    "profile": "family",
    "upstream": "quad9-dot",
    "safesearch": False,
    "updates": "off",
    "resilience": "loud",
}


def ask(prompt, default):
    try:
        answer = input(f"{prompt} [{default}]: ").strip()
    except EOFError:
        answer = ""
    return answer or default


def ask_yes(prompt, default=False):
    word = ask(prompt + " (yes/no)", "yes" if default else "no")
    return word.lower().startswith("y")


# ------------------------------------------------------------ preflight

def _default_gateway():
    try:
        with open("/proc/net/route", encoding="utf-8") as fh:
            for line in fh.readlines()[1:]:
                parts = line.split()
                if parts[1] == "00000000":
                    raw = int(parts[2], 16)
                    return ".".join(
                        str((raw >> (8 * i)) & 0xFF) for i in range(4))
    except OSError:
        pass
    return None


def run_preflight(config):
    """Check what can be checked, warn honestly about the rest.

    Returns a list of (level, message) — level 'ok', 'note', or
    'problem' — and prints them in plain language.
    """
    results = []
    rcfg = config.get("resolver", {})
    port = int(rcfg.get("port", 53))
    bind = rcfg.get("bind", "0.0.0.0")

    if sys.version_info >= (3, 10):
        results.append(("ok", f"Python {sys.version_info.major}."
                              f"{sys.version_info.minor} is new "
                              f"enough."))
    else:
        results.append(("problem", "Python 3.10 or newer is needed."))

    port_state = "free"
    for family, kind in ((socket.AF_INET, socket.SOCK_DGRAM),
                         (socket.AF_INET, socket.SOCK_STREAM)):
        probe = socket.socket(family, kind)
        try:
            probe.bind((bind, port))
        except PermissionError:
            port_state = "privileged"
        except OSError:
            port_state = "in-use"
        finally:
            probe.close()
        if port_state == "in-use":
            break
    if port_state == "free":
        results.append(("ok", f"Port {port} (the DNS port) is free "
                              f"on this machine."))
    elif port_state == "privileged":
        results.append(("note", f"Port {port} is a privileged port: "
                                f"this installer cannot bind it to "
                                f"check, but the systemd unit grants "
                                f"the guardian exactly that one "
                                f"permission and no more."))
    else:
        results.append(("problem", f"Port {port} is already in use "
                                   f"on this machine — something "
                                   f"(often a stub resolver) owns it. "
                                   f"DEPLOY.md explains the fix."))

    try:
        probe = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        probe.bind(("::1", 0))
        probe.close()
        results.append(("ok", "IPv6 works on this machine; the "
                              "guardian will listen on IPv6 too."))
    except OSError:
        results.append(("note", "IPv6 is not available on this "
                                "machine, so the guardian will "
                                "cover IPv4 only. Devices that ask "
                                "other resolvers over IPv6 are not "
                                "covered — DEPLOY.md has the router "
                                "settings that close that door."))

    gateway = _default_gateway()
    results.append((
        "note",
        "One thing we cannot test from here: if your router "
        "relays DNS itself, every device's questions arrive "
        "wearing the router's address"
        + (f" ({gateway})" if gateway else "")
        + ", and the guardian sees one device instead of many. "
          "The fix is to have the router hand out this machine's "
          "address as the DNS server directly, with any 'DNS "
          "relay' or 'DNS proxy' setting off (DEPLOY.md §5). The "
          "first weekly report makes it obvious if this is "
          "happening: all questions appear to come from a single "
          "device."))
    print("Preflight — what we checked before changing anything:")
    marks = {"ok": "  ok  ", "note": "  note", "problem": "  STOP"}
    for level, message in results:
        print(f"{marks[level]}  {message}")
    print()
    return results


# ------------------------------------------------------------ systemd

def _unit(name, description, exec_start, extra_service="",
          working=BASE):
    return (f"[Unit]\nDescription={description}\n"
            f"After=network-online.target\n"
            f"Wants=network-online.target\n\n"
            f"[Service]\nType=simple\nWorkingDirectory={working}\n"
            f"ExecStart={exec_start}\n{extra_service}"
            f"NoNewPrivileges=true\nPrivateTmp=true\n\n"
            f"[Install]\nWantedBy=multi-user.target\n")


def write_systemd_units(config, activate=False):
    """Generate the units (and timers) for this install.

    They are written to deploy/generated/ with this machine's real
    paths filled in. Activation — copying them into
    /etc/systemd/system and enabling them — happens only when
    `activate` is set (install.py --systemd, run with sudo): the
    installer never starts services as a side effect of answering
    questions. Returns the list of file names written.
    """
    out_dir = os.path.join(BASE, "deploy", "generated")
    os.makedirs(out_dir, exist_ok=True)
    python = sys.executable or "/usr/bin/python3"
    data_path = os.path.join(
        BASE, config.get("paths", {}).get("data_dir", "data"))
    sandbox = ("AmbientCapabilities=CAP_NET_BIND_SERVICE\n"
               "CapabilityBoundingSet=CAP_NET_BIND_SERVICE\n"
               "ProtectSystem=strict\n"
               f"ReadWritePaths={data_path}\n")
    units = {
        "home-dome.service": _unit(
            "home-dome",
            "Home Dome guardian (DNS filter and household log)",
            f"{python} {os.path.join(BASE, 'guardian.py')}",
            "Restart=on-failure\nRestartSec=5\n" + sandbox),
        "home-dome-watchdog.service": _unit(
            "home-dome-watchdog",
            "Home Dome watchdog (watches the guardian)",
            f"{python} {os.path.join(BASE, 'watchdog.py')}",
            "Restart=always\nRestartSec=10\n" + sandbox),
        "home-dome-report.service":
            "[Unit]\nDescription=Home Dome weekly report\n\n"
            "[Service]\nType=oneshot\n"
            f"WorkingDirectory={BASE}\n"
            f"ExecStart={python} {os.path.join(BASE, 'report.py')}\n",
        "home-dome-report.timer":
            "[Unit]\nDescription=Weekly Home Dome report "
            "(Sunday, 7 p.m.)\n\n"
            "[Timer]\nOnCalendar=Sun *-*-* 19:00:00\n"
            "Persistent=true\nUnit=home-dome-report.service\n\n"
            "[Install]\nWantedBy=timers.target\n",
    }
    if config.get("lists", {}).get("scheduled_update"):
        units["home-dome-lists.service"] = (
            "[Unit]\nDescription=Home Dome blocking-list update "
            "(owner-scheduled fetch of public list files)\n\n"
            "[Service]\nType=oneshot\n"
            f"WorkingDirectory={BASE}\n"
            f"ExecStart={python} {os.path.join(BASE, 'lists.py')} "
            "update\n")
        units["home-dome-lists.timer"] = (
            "[Unit]\nDescription=Weekly Home Dome list update\n\n"
            "[Timer]\nOnCalendar=weekly\nPersistent=true\n"
            "Unit=home-dome-lists.service\n\n"
            "[Install]\nWantedBy=timers.target\n")
    for name, text in units.items():
        with open(os.path.join(out_dir, name), "w",
                  encoding="utf-8") as fh:
            fh.write(text)

    installed = False
    if activate and os.geteuid() == 0 \
            and os.path.isdir("/run/systemd/system"):
        try:
            for name in units:
                shutil.copyfile(os.path.join(out_dir, name),
                                os.path.join("/etc/systemd/system",
                                             name))
            subprocess.run(["systemctl", "daemon-reload"],
                           check=False, timeout=60)
            enable = ["home-dome", "home-dome-watchdog",
                      "home-dome-report.timer"]
            if "home-dome-lists.timer" in units:
                enable.append("home-dome-lists.timer")
            subprocess.run(["systemctl", "enable", "--now"] + enable,
                           check=False, timeout=60)
            installed = True
        except (OSError, subprocess.SubprocessError):
            installed = False
    if installed:
        print("systemd units installed and enabled (report timer "
              "included).")
    else:
        print("systemd units written to deploy/generated/. To "
              "install and start them, either:")
        print(f"  sudo {sys.executable} "
              f"{os.path.join(BASE, 'install.py')} --systemd")
        print("or by hand:")
        print(f"  sudo cp {out_dir}/*.service {out_dir}/*.timer "
              f"/etc/systemd/system/")
        print("  sudo systemctl daemon-reload")
        print("  sudo systemctl enable --now home-dome "
              "home-dome-watchdog home-dome-report.timer")
        if "home-dome-lists.timer" in units:
            print("  sudo systemctl enable --now "
                  "home-dome-lists.timer")
    print()
    return sorted(units)


# ------------------------------------------------------------ install

def do_install(answers=None):
    config_path = os.path.join(BASE, "config.json")
    with open(config_path, encoding="utf-8") as fh:
        config = json.load(fh)
    interactive = answers is None
    if interactive:
        answers = {}
        print("Home Dome install. Every question has a safe "
              "default — press enter to take it.")
        answers["household"] = ask(
            "1. What should the weekly report call your household?",
            config.get("household", {}).get("name", "this household"))
        answers["alerts"] = ask(
            "2. Where should alerts go? Enter for a file on this "
            "machine, or paste a webhook address",
            "file")
        answers["profile"] = ask(
            "3. Protection profile: family, standard, or light?",
            config.get("profile", {}).get("name", "family")).lower()
        print("4. Who should answer the questions we allow through?")
        print("   Whoever runs that service sees the names your "
              "house asks about — that is how DNS works; there is "
              "no version where nobody answers. 'Encrypted' means "
              "nobody in between can read the names on the way.")
        print("   a) Quad9, encrypted (recommended)")
        print("   b) Quad9, plain")
        print("   c) Cloudflare, encrypted")
        print("   d) A resolver running on this machine (for "
              "households running their own, e.g. Unbound)")
        print("   e) Somewhere else — you type the address, plain")
        letter = ask("   Your choice", "a").lower()
        answers["upstream"] = UPSTREAM_LETTERS.get(letter,
                                                   "quad9-dot")
        if answers["upstream"] == "custom":
            answers["custom_upstream"] = ask(
                "   The resolver's address", "9.9.9.9")
        answers["safesearch"] = ask_yes(
            "5. Turn on SafeSearch forcing for the children's "
            "devices? It answers their searches with a signpost "
            "to the search engines' own safe versions (Google, "
            "YouTube, Bing, DuckDuckGo). It cannot see inside "
            "encrypted traffic, and a browser using its own "
            "encrypted DNS walks around it entirely — that limit "
            "is real and is written down in DEPLOY.md", False)
        print("6. Blocking-list updates. The lists are the "
              "guardian's eyes, and eyes go stale.")
        print("   off    — you bring updates in by hand or USB "
              "(lists.py import). Nothing is ever fetched.")
        print("   weekly — this machine fetches the same public "
              "list files anyone can download, on a timer. The "
              "fetch carries nothing about your household: no "
              "account, no key, no identifier. Just a file "
              "download, like anyone else's.")
        answers["updates"] = ask("   Your choice", "off").lower()
        print("7. If this machine dies, what should the house's "
              "internet do?")
        print("   a) Stop loudly (recommended). The router points "
              "only here; the house notices at once and the "
              "watchdog says why. Protection never silently "
              "lapses.")
        print("   b) Fall back softly. You add your old DNS as "
              "the router's second server; the house stays "
              "online, but questions that go there are neither "
              "filtered nor written down.")
        answers["resilience"] = (
            "fallback" if ask("   Your choice", "a").lower() == "b"
            else "loud")

    household = answers.get("household") or "this household"
    alert_dest = answers.get("alerts") or "file"
    profile = (answers.get("profile") or "family").lower()
    if profile not in PROFILES:
        print(f"Profile '{profile}' is not one of "
              f"{', '.join(PROFILES)}. Using family.")
        profile = "family"

    config.setdefault("household", {})["name"] = household
    config.setdefault("profile", {})["name"] = profile
    alerts = config.setdefault("alerts", {})
    alerts["file"] = True
    alerts["webhook_url"] = "" if alert_dest == "file" else alert_dest
    if alert_dest != "file":
        print("One sentence of honesty about that webhook: alerts "
              "sent to it leave this house and pass through whoever "
              "runs that service, carrying device names and times. "
              "The file copy on this machine always stays.")

    upstream_key = answers.get("upstream") or "quad9-dot"
    rcfg = config.setdefault("resolver", {})
    if upstream_key == "custom":
        custom_ip = answers.get("custom_upstream") or "9.9.9.9"
        rcfg.update({
            "upstream_dns": custom_ip,
            "upstream_transport": "udp",
            "upstream_port": 53,
            "upstream_tcp_port": 53,
            "upstream_label": custom_ip,
            "upstream_dot_hostname": "",
        })
        upstream_label = custom_ip
    else:
        preset = UPSTREAM_PRESETS.get(upstream_key,
                                      UPSTREAM_PRESETS["quad9-dot"])
        rcfg.update({
            "upstream_dns": preset["upstream_dns"],
            "upstream_transport": preset["upstream_transport"],
            "upstream_port": preset["upstream_port"],
            "upstream_tcp_port": preset["upstream_tcp_port"],
            "upstream_dot_port": preset["upstream_dot_port"],
            "upstream_dot_hostname": preset["upstream_dot_hostname"],
            "upstream_label": preset["label"],
        })
        upstream_label = preset["label"]

    safesearch = answers.get("safesearch")
    if isinstance(safesearch, str):
        safesearch = safesearch.lower().startswith("y")
    config.setdefault("safesearch", {})["enabled"] = bool(safesearch)
    updates = str(answers.get("updates") or "off").lower()
    config.setdefault("lists", {})["scheduled_update"] = (
        updates == "weekly")
    resilience = answers.get("resilience") or "loud"
    config["resilience"] = ("fallback" if resilience == "fallback"
                            else "loud")

    if os.path.exists(config_path):
        shutil.copyfile(config_path, config_path + ".bak")
    with open(config_path, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=2, sort_keys=True)
        fh.write("\n")

    data_dir = os.path.join(
        BASE, config.get("paths", {}).get("data_dir", "data"))
    os.makedirs(data_dir, exist_ok=True)
    with open(os.path.join(data_dir, "INSTALLED"), "w",
              encoding="utf-8") as fh:
        fh.write("Home Dome installed. This file marks the data "
                 "directory as generated; uninstall removes it.\n")

    print()
    run_preflight(config)
    write_systemd_units(config)

    print(f"Installed for {household}. Profile: {profile}. "
          f"Alerts: {'file only' if not alerts['webhook_url'] else 'file + webhook'}.")
    print(f"Allowed questions are answered by {upstream_label} "
          f"({rcfg.get('upstream_transport')}"
          f"{', encrypted' if rcfg.get('upstream_transport') == 'dot' else ''}).")
    print(f"SafeSearch forcing for children's devices: "
          f"{'on' if config['safesearch']['enabled'] else 'off'}.")
    print(f"List updates: "
          f"{'weekly fetch of public files' if config['lists']['scheduled_update'] else 'off — bring them in with lists.py import'}.")
    if config["resilience"] == "fallback":
        print("Resilience: you chose the soft fallback. In your "
              "router, add your old DNS as the SECOND DNS server. "
              "Know the cost: any question a device sends there is "
              "not filtered and not written down.")
    else:
        print("Resilience: you chose loud failure. In your router, "
              "point DNS only at this machine, with no second "
              "server.")
    print("Left to do by hand (DEPLOY.md walks through both):")
    print("  1. Start the guardian and watchdog (the systemd "
          "commands above, or by hand: python3 guardian.py and "
          "python3 watchdog.py).")
    print("  2. Point your router's DNS at this machine's address, "
          "and give your devices fixed addresses so their names "
          "stick.")
    print()
    import reviewcard
    card_path = reviewcard.write_card(config, BASE)
    print(f"Your review card is written to {card_path} — every "
          f"choice above, on one page:")
    print()
    print(reviewcard.render_card(config, BASE))
    return config


def do_uninstall():
    config_path = os.path.join(BASE, "config.json")
    data_dir = os.path.join(BASE, "data")
    if os.path.exists(config_path):
        try:
            with open(config_path, encoding="utf-8") as fh:
                data_dir = os.path.join(
                    BASE, json.load(fh).get("paths", {}).get(
                        "data_dir", "data"))
        except (ValueError, OSError):
            pass
    print("This removes the generated data (the household's own "
          "logs, device names, and alerts) from this machine. Any "
          "systemd units in /etc/systemd/system are yours to "
          "disable (systemctl disable --now home-dome "
          "home-dome-watchdog home-dome-report.timer).")
    answer = ask("Type yes to remove it", "no")
    if answer.lower() == "yes" and os.path.isdir(data_dir):
        shutil.rmtree(data_dir)
        print(f"Removed {data_dir}.")
    else:
        print("Left the data in place.")
    print("The code stays where it is; delete the folder to remove "
          "it. Remember to point your router's DNS back to its old "
          "setting.")


def main():
    parser = argparse.ArgumentParser(description="Home Dome installer")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--household", default=None,
                        help="non-interactive: household name")
    parser.add_argument("--alerts", default=None,
                        help="non-interactive: 'file' or a webhook URL")
    parser.add_argument("--profile", default=None,
                        help="non-interactive: family, standard, or light")
    parser.add_argument("--upstream", default=None,
                        help="non-interactive: quad9-dot, quad9-plain, "
                             "cloudflare-dot, local, or custom:<address>")
    parser.add_argument("--safesearch", default=None,
                        help="non-interactive: yes or no")
    parser.add_argument("--updates", default=None,
                        help="non-interactive: off or weekly")
    parser.add_argument("--resilience", default=None,
                        help="non-interactive: loud or fallback")
    parser.add_argument("--systemd", action="store_true",
                        help="only (re)generate the systemd units "
                             "from the current config and, as root, "
                             "install and enable them")
    parser.add_argument("--defaults", action="store_true",
                        help="non-interactive: install with the "
                             "standard choices and leave a review "
                             "card naming each one (the image's "
                             "first boot uses this)")
    parser.add_argument("--card", action="store_true",
                        help="reprint the review card from the "
                             "current config.json and rewrite "
                             "REVIEW-CARD.txt; changes nothing else")
    args = parser.parse_args()
    if args.uninstall:
        do_uninstall()
        return
    if args.systemd:
        with open(os.path.join(BASE, "config.json"),
                  encoding="utf-8") as fh:
            write_systemd_units(json.load(fh), activate=True)
        return
    if args.card:
        import reviewcard
        with open(os.path.join(BASE, "config.json"),
                  encoding="utf-8") as fh:
            current = json.load(fh)
        card_path = reviewcard.write_card(current, BASE)
        print(f"Review card written to {card_path}:")
        print()
        print(reviewcard.render_card(current, BASE))
        return
    answers = None
    if args.defaults:
        answers = dict(DEFAULT_ANSWERS)
        try:
            with open(os.path.join(BASE, "config.json"),
                      encoding="utf-8") as fh:
                answers["household"] = json.load(fh).get(
                    "household", {}).get("name", "this household")
        except (OSError, ValueError):
            answers["household"] = "this household"
    elif any(value is not None for value in (
            args.household, args.alerts, args.profile, args.upstream,
            args.safesearch, args.updates, args.resilience)):
        answers = {
            "household": args.household or "this household",
            "alerts": args.alerts or "file",
            "profile": (args.profile or "family").lower(),
            "safesearch": (args.safesearch or "no").lower()
                          .startswith("y"),
            "updates": (args.updates or "off").lower(),
            "resilience": (args.resilience or "loud").lower(),
        }
        upstream = args.upstream or "quad9-dot"
        if upstream.startswith("custom:"):
            answers["upstream"] = "custom"
            answers["custom_upstream"] = upstream.split(":", 1)[1]
        else:
            answers["upstream"] = upstream
    do_install(answers)


if __name__ == "__main__":
    main()
