#!/bin/sh
# Home Dome in a container — one code path, another door.
#
# First start installs the guardian with the standard choices,
# running the very same `install.py --defaults` the Pi image's
# first boot runs, so the config and the review card are the
# installer's own, not a container dialect. The install happens
# once. Afterwards the household's config lives on the data
# volume next to the diary (config.json is a link to
# data/config.json), so recreating the container loses nothing
# and changes nothing.
#
# Then three processes run as one appliance: the guardian, the
# watchdog, and the weekly report loop. If the guardian or the
# watchdog dies, the container exits whole and the runtime's
# restart policy (see the compose file) revives everything
# together rather than leaving half an appliance running.
set -u
APP=${HOMEDOME_APP:-/opt/home-dome}
cd "$APP" || exit 1

if [ -f data/config.json ]; then
    ln -sf data/config.json config.json
elif [ ! -f data/INSTALLED ]; then
    echo "Home Dome: first start in this container."
    echo "Installing with the standard choices — the review"
    echo "card printed below says what they are, in plain words."
    python3 install.py --defaults || exit 1
    cp config.json data/config.json
    ln -sf data/config.json config.json
fi

# The review card is regenerated if a recreated container lost
# it; it is drawn from the config, so it always tells the truth
# about this house's choices.
if [ ! -f REVIEW-CARD.txt ]; then
    python3 -c "import guardian, reviewcard; reviewcard.write_card(guardian.load_config('.'), '.')" \
        || true
fi

if [ "${HOMEDOME_INSTALL_ONLY:-}" = "1" ]; then
    echo "Install-only run requested (HOMEDOME_INSTALL_ONLY=1);"
    echo "stopping here, before any service starts."
    exit 0
fi

PIDS=""
cleanup() {
    # shellcheck disable=SC2086
    kill $PIDS 2>/dev/null
    exit 0
}
trap cleanup TERM INT

python3 docker/report-loop.py &
PIDS="$PIDS $!"
python3 watchdog.py &
DOG_PID=$!
PIDS="$PIDS $DOG_PID"
python3 guardian.py &
GUARD_PID=$!
PIDS="$PIDS $GUARD_PID"

while kill -0 "$GUARD_PID" 2>/dev/null \
        && kill -0 "$DOG_PID" 2>/dev/null; do
    sleep 2
done
echo "Home Dome: the guardian or the watchdog stopped; exiting"
echo "so the container can be restarted whole."
# shellcheck disable=SC2086
kill $PIDS 2>/dev/null
exit 1
