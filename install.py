"""Home Dome installer — one command, at most three questions.

    python3 install.py

That is the whole install. It asks:

  1. What should the weekly report call your household?
  2. Where should alerts go — a file on this machine (just press
     enter), or a webhook address you paste in?
  3. Which protection profile — family, standard, or light?

Everything else has a safe default. It writes config.json, creates
the data directory, and prints the two things left to do by hand:
start the guardian, and point your router's DNS at this machine
(DEPLOY.md walks through both, slowly).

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
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
PROFILES = ("family", "standard", "light")


def ask(prompt, default):
    try:
        answer = input(f"{prompt} [{default}]: ").strip()
    except EOFError:
        answer = ""
    return answer or default


def do_install(answers=None):
    config_path = os.path.join(BASE, "config.json")
    with open(config_path, encoding="utf-8") as fh:
        config = json.load(fh)

    if answers is None:
        print("Home Dome install. Three questions, all with safe "
              "defaults — press enter to take the default.")
        household = ask(
            "1. What should the weekly report call your household?",
            config.get("household", {}).get("name", "this household"))
        alert_dest = ask(
            "2. Where should alerts go? Enter for a file on this "
            "machine, or paste a webhook address",
            "file")
        profile = ask(
            "3. Protection profile: family, standard, or light?",
            config.get("profile", {}).get("name", "family")).lower()
    else:
        household, alert_dest, profile = answers

    if profile not in PROFILES:
        print(f"Profile '{profile}' is not one of {', '.join(PROFILES)}. "
              f"Using family.")
        profile = "family"

    config.setdefault("household", {})["name"] = household
    config.setdefault("profile", {})["name"] = profile
    alerts = config.setdefault("alerts", {})
    alerts["file"] = True
    alerts["webhook_url"] = "" if alert_dest == "file" else alert_dest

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
    print(f"Installed for {household}. Profile: {profile}. "
          f"Alerts: {'file only' if not alerts['webhook_url'] else 'file + webhook'}.")
    print("Two things left, both in DEPLOY.md:")
    print("  1. Start the guardian:  python3 guardian.py")
    print("     (and the watchdog beside it:  python3 watchdog.py)")
    print("  2. Point your router's DNS at this machine's address,")
    print("     and give your devices fixed addresses so their names stick.")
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
    print("This removes the generated data (the household's own logs, "
          "device names, and alerts) from this machine.")
    answer = ask("Type yes to remove it", "no")
    if answer.lower() == "yes" and os.path.isdir(data_dir):
        shutil.rmtree(data_dir)
        print(f"Removed {data_dir}.")
    else:
        print("Left the data in place.")
    print("The code stays where it is; delete the folder to remove it. "
          "Remember to point your router's DNS back to its old setting.")


def main():
    parser = argparse.ArgumentParser(description="Home Dome installer")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--household", default=None,
                        help="non-interactive: household name")
    parser.add_argument("--alerts", default=None,
                        help="non-interactive: 'file' or a webhook URL")
    parser.add_argument("--profile", default=None,
                        help="non-interactive: family, standard, or light")
    args = parser.parse_args()
    if args.uninstall:
        do_uninstall()
        return
    answers = None
    if args.household is not None or args.alerts is not None \
            or args.profile is not None:
        answers = (args.household or "this household",
                   args.alerts or "file",
                   (args.profile or "family").lower())
    do_install(answers)


if __name__ == "__main__":
    main()
