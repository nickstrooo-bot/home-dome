#!/bin/sh
# Home Dome first boot.
#
# Runs once on a fresh SD image (see home-dome-firstboot.service):
#
#   1. Installs the guardian with the standard choices
#      (install.py --defaults) — unless it is already installed.
#   2. On real hardware, activates the systemd units the install
#      generated (guardian, watchdog, weekly report timer).
#   3. Waits for the guardian to answer its own name.
#   4. Runs the self-check and saves what it said.
#   5. Copies the review card and the self-check onto the boot
#      partition, where any computer can read them.
#   6. Writes the FIRST-BOOT-DONE marker and retires. The marker
#      — and the unit's ConditionPathExists — mean this script
#      never runs twice. If the install itself fails, no marker
#      is written and the next boot tries again.
#
# Everything is logged to data/first-boot.log in the Home Dome
# folder. Nothing here phones home; the only network the guardian
# will ever use is the upstream the review card names.
#
# Test hooks (used by the self-test's first-boot simulation, and
# by nobody else): HOMEDOME_ROOT prefixes every path, so the
# whole flow can run inside a sandbox directory on any machine;
# HOMEDOME_SIMULATE=1 starts the guardian and watchdog directly
# instead of through systemd, because a sandbox has no systemd.
# On a real Pi both are unset.

set -u

ROOT="${HOMEDOME_ROOT:-}"
APP="$ROOT/opt/home-dome"
PY="${PYTHON:-python3}"
DATA="$APP/data"
MARKER="$DATA/FIRST-BOOT-DONE"

if [ -f "$MARKER" ]; then
    exit 0
fi
if [ ! -d "$APP" ]; then
    echo "home-dome first boot: $APP does not exist" >&2
    exit 1
fi
mkdir -p "$DATA"
exec >>"$DATA/first-boot.log" 2>&1
echo "=== home-dome first boot: $(date -u '+%Y-%m-%d %H:%M:%S UTC') ==="
cd "$APP" || exit 1

# 1. Install, unless a previous boot (or the image builder) did.
if [ ! -f "$DATA/INSTALLED" ]; then
    echo "installing with the standard choices (install.py --defaults)"
    if ! "$PY" install.py --defaults; then
        echo "first boot: the install failed; no marker written, " \
             "so the next boot will try again"
        exit 1
    fi
else
    echo "already installed; skipping the install step"
fi

# 2. Activate the units — real hardware only. In a sandbox there
# is no systemd to talk to, and install.py --systemd would aim at
# the host's /etc, which is not ours to touch.
if [ -z "$ROOT" ] && command -v systemctl >/dev/null 2>&1; then
    "$PY" install.py --systemd || \
        echo "first boot: systemd activation did not complete; " \
             "the units are in deploy/generated/ and DEPLOY.md " \
             "shows the manual step"
fi

# 2b. Simulation: stand the services up directly.
SIM_PIDS=""
if [ "${HOMEDOME_SIMULATE:-}" = "1" ]; then
    "$PY" guardian.py &
    SIM_PIDS="$SIM_PIDS $!"
    "$PY" watchdog.py &
    SIM_PIDS="$SIM_PIDS $!"
    echo "simulation: guardian and watchdog started directly ($SIM_PIDS)"
fi

# 3. Wait for the guardian to answer its own name.
echo "waiting for the guardian to answer"
"$PY" - <<'PYEOF'
import json
import sys
import time

sys.path.insert(0, ".")
import watchdog

with open("config.json", encoding="utf-8") as fh:
    cfg = json.load(fh)
port = int(cfg.get("resolver", {}).get("port", 53))
domain = cfg.get("watchdog", {}).get("probe_domain", "home.dome")
for _ in range(45):
    if watchdog.probe("127.0.0.1", port, domain, timeout=2.0):
        sys.exit(0)
    time.sleep(2)
sys.exit(1)
PYEOF
if [ $? -eq 0 ]; then
    echo "the guardian answers"
else
    echo "the guardian did not answer within 90 seconds; running " \
         "the self-check anyway, so its verdict is on record"
fi

# 4. The self-check, saved where the household can find it.
"$PY" selfcheck.py >"$DATA/first-boot-check.txt" 2>&1 || \
    echo "the self-check reported failures; see first-boot-check.txt"

# 5. The card and the check, onto the boot partition if there is
# one — that partition is the one any computer can read.
for boot in "$ROOT/boot/firmware" "$ROOT/boot"; do
    if [ -d "$boot" ]; then
        cp "$APP/REVIEW-CARD.txt" "$boot/REVIEW-CARD.txt" 2>/dev/null || true
        cp "$DATA/first-boot-check.txt" "$boot/FIRST-BOOT-CHECK.txt" \
            2>/dev/null || true
        break
    fi
done

# 6. Retire.
if [ -n "$SIM_PIDS" ]; then
    # shellcheck disable=SC2086
    kill $SIM_PIDS 2>/dev/null || true
fi
if [ -z "$ROOT" ] && command -v systemctl >/dev/null 2>&1; then
    systemctl disable home-dome-firstboot.service >/dev/null 2>&1 || true
fi
touch "$MARKER"
echo "=== home-dome first boot: done ==="
exit 0
