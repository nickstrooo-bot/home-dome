#!/usr/bin/env bash
# Home Dome SD image builder.
#
# Assembles a Raspberry Pi OS Lite (64-bit) image that carries the
# Home Dome guardian and installs itself on first boot — the
# ten-minute path: flash, plug in, read the review card.
#
#   image/build-image.sh                     full build (needs root)
#   image/build-image.sh --payload-only DIR  assemble just the
#                                            payload into DIR
#                                            (no root, no image)
#
# Inputs (all overridable; see image/README.md for the full story):
#   HOMEDOME_BASE_URL   where the stock Raspberry Pi OS Lite
#                       image lives (default: the pinned release
#                       below). Its published .sha256 is fetched
#                       from the same place and checked — an image
#                       that fails its checksum is never used.
#   HOMEDOME_IMAGE_WORK scratch + download cache
#                       (default: image/.work)
#   HOMEDOME_IMAGE_OUT  where the finished image lands
#                       (default: image/dist)
#   --pi-user NAME --pi-password PASS
#                       create that login on the image (written
#                       to the boot partition as userconf.txt, the
#                       Raspberry Pi way). Without them the image
#                       ships without a login and Pi OS asks at
#                       the console on first boot.
#   --no-ssh            do not enable SSH (it is on by default,
#                       because a headless guardian needs a door;
#                       the login above is its lock)
#
# The full build needs loop devices (losetup) to open the image's
# two partitions. On a machine without them it stops after the
# payload — which is still a product: the payload, the verified
# base image, and the checksums are all left in place, and this
# script says plainly which steps ran and which did not.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
BASE_NAME="2026-12-24-raspios-trixie-arm64-lite.img.xz"
BASE_URL="${HOMEDOME_BASE_URL:-https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-24/$BASE_NAME}"
WORK_DIR="${HOMEDOME_IMAGE_WORK:-$SCRIPT_DIR/.work}"
OUT_DIR="${HOMEDOME_IMAGE_OUT:-$SCRIPT_DIR/dist}"
OUT_NAME="home-dome-raspios-lite-arm64.img.xz"

PAYLOAD_ONLY=""
PI_USER=""
PI_PASSWORD=""
ENABLE_SSH=1

while [ $# -gt 0 ]; do
    case "$1" in
        --payload-only) PAYLOAD_ONLY="$2"; shift 2 ;;
        --pi-user) PI_USER="$2"; shift 2 ;;
        --pi-password) PI_PASSWORD="$2"; shift 2 ;;
        --no-ssh) ENABLE_SSH=0; shift ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done

# ------------------------------------------------------------ payload

build_payload() {
    local dest="$1"
    echo "assembling payload in $dest"
    rm -rf "$dest"
    mkdir -p "$dest/rootfs/opt/home-dome" \
             "$dest/rootfs/etc/systemd/system/multi-user.target.wants" \
             "$dest/boot"
    # The excludes below are load-bearing, not tidiness. The
    # payload destination and the qemu test's work dir can both
    # live INSIDE the project tree; a tar that copies the tree
    # without excluding them copies the build into itself,
    # recursively, until the disk gives out. (That is not a
    # parable: it happened, and ate 84 GB.) So: every work dir
    # this project uses is excluded by name, and the destination
    # and work dirs are excluded dynamically wherever they sit.
    local dyn_excludes=()
    local rel
    for p in "$dest" "$WORK_DIR"; do
        rel="$(realpath --relative-to="$PROJECT_DIR" "$p" 2>/dev/null || true)"
        case "$rel" in
            ""|..|../*) ;;
            *) dyn_excludes+=(--exclude="./$rel" --exclude="./$rel/**") ;;
        esac
    done
    (cd "$PROJECT_DIR" && tar \
        --exclude='./data' \
        --exclude='./REVIEW-CARD.txt' \
        --exclude='./deploy/generated' \
        --exclude='./image/.work' \
        --exclude='./image/dist' \
        --exclude='./image/payload-out' \
        --exclude='./image/qemu/.work-qemu' \
        --exclude='./lists/previous' \
        --exclude='./.git' \
        --exclude='__pycache__' \
        --exclude='*.pyc' \
        "${dyn_excludes[@]}" \
        -cf - .) | tar -xf - -C "$dest/rootfs/opt/home-dome"
    # The shipped config.json is the sample household's (the
    # Hartleys are the fixture, not a default). Scrub the payload
    # copy back to a stranger's starting point: no name, no known
    # devices. Everything else — the resolver choice included —
    # is the installer's documented default, and the first boot's
    # --defaults install re-states it on the review card.
    python3 - "$dest/rootfs/opt/home-dome/config.json" <<'PYEOF'
import json
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    config = json.load(fh)
config.setdefault("household", {})["name"] = "this household"
config.setdefault("devices", {})["known"] = []
with open(path, "w", encoding="utf-8") as fh:
    json.dump(config, fh, indent=2, sort_keys=True)
    fh.write("\n")
PYEOF
    chmod +x "$dest/rootfs/opt/home-dome/image/firstboot/first-boot.sh"
    cp "$SCRIPT_DIR/firstboot/home-dome-firstboot.service" \
       "$dest/rootfs/etc/systemd/system/home-dome-firstboot.service"
    ln -s ../home-dome-firstboot.service \
       "$dest/rootfs/etc/systemd/system/multi-user.target.wants/home-dome-firstboot.service"
    cp "$SCRIPT_DIR/boot/READ-ME-FIRST.txt" "$dest/boot/READ-ME-FIRST.txt"
    echo "payload assembled: $(du -sh "$dest" | cut -f1), " \
         "$(find "$dest" -type f | wc -l) files"
}

if [ -n "$PAYLOAD_ONLY" ]; then
    build_payload "$PAYLOAD_ONLY"
    exit 0
fi

# ------------------------------------------------------------ full build

mkdir -p "$WORK_DIR" "$OUT_DIR"
BASE_FILE="$WORK_DIR/$BASE_NAME"
if [ ! -f "$BASE_FILE" ]; then
    echo "downloading the stock image: $BASE_URL"
    # Resumed, retried: half a gigabyte over a household-grade
    # connection drops often enough that a single attempt is not
    # a plan. The checksum below is the real judge either way.
    attempt=1
    while [ $attempt -le 8 ]; do
        if curl -fL -C - -o "$BASE_FILE" "$BASE_URL"; then
            break
        fi
        echo "download interrupted (attempt $attempt); resuming"
        attempt=$((attempt + 1))
        sleep 3
    done
fi
echo "verifying the stock image against its published checksum"
curl -fsSL -o "$WORK_DIR/$BASE_NAME.sha256" "$BASE_URL.sha256"
(cd "$WORK_DIR" && sha256sum -c "$BASE_NAME.sha256")

PAYLOAD="$WORK_DIR/payload"
build_payload "$PAYLOAD"

echo "decompressing the stock image (this takes a few minutes)"
WORK_IMG="$WORK_DIR/home-dome.img"
xz -dc "$BASE_FILE" > "$WORK_IMG"

LOOP=""
MNT_ROOT="$WORK_DIR/mnt-root"
MNT_BOOT="$WORK_DIR/mnt-boot"
cleanup() {
    mountpoint -q "$MNT_BOOT" && umount "$MNT_BOOT" || true
    mountpoint -q "$MNT_ROOT" && umount "$MNT_ROOT" || true
    [ -n "$LOOP" ] && losetup -d "$LOOP" 2>/dev/null || true
}
trap cleanup EXIT

if ! LOOP="$(losetup -fP --show "$WORK_IMG" 2>/dev/null)"; then
    echo "" >&2
    echo "STOP: this machine has no loop devices, so the image's" >&2
    echo "partitions cannot be opened here. Nothing was written" >&2
    echo "into the image. What you DO have, verified:" >&2
    echo "  - the stock image, checksum-checked: $BASE_FILE" >&2
    echo "  - the assembled payload:              $PAYLOAD" >&2
    echo "Run this script as root on a machine with loop devices" >&2
    echo "(any ordinary Linux box) to finish the assembly." >&2
    exit 3
fi
mkdir -p "$MNT_ROOT" "$MNT_BOOT"
mount "${LOOP}p2" "$MNT_ROOT"
mount "${LOOP}p1" "$MNT_BOOT"

echo "copying the payload into the image"
cp -a "$PAYLOAD/rootfs/." "$MNT_ROOT/"
cp -a "$PAYLOAD/boot/." "$MNT_BOOT/"
if [ "$ENABLE_SSH" = "1" ]; then
    touch "$MNT_BOOT/ssh"
fi
if [ -n "$PI_USER" ]; then
    if [ -z "$PI_PASSWORD" ]; then
        echo "--pi-user needs --pi-password with it" >&2
        exit 2
    fi
    HASH="$(printf '%s' "$PI_PASSWORD" | openssl passwd -6 -stdin)"
    printf '%s:%s\n' "$PI_USER" "$HASH" > "$MNT_BOOT/userconf.txt"
    echo "login created for user '$PI_USER' (change the password " \
         "at first sign-in)"
else
    echo "NOTE: no --pi-user given. The image ships without a " \
         "login; Pi OS will ask you to create one at the console " \
         "on first boot."
fi
sync
umount "$MNT_BOOT"
umount "$MNT_ROOT"
losetup -d "$LOOP"
LOOP=""
trap - EXIT

echo "compressing the finished image (the slow step; go and make tea)"
xz -T0 -c "$WORK_IMG" > "$OUT_DIR/$OUT_NAME"
(cd "$OUT_DIR" && sha256sum "$OUT_NAME" > "$OUT_NAME.sha256")
echo ""
echo "done:"
echo "  image:    $OUT_DIR/$OUT_NAME"
echo "  checksum: $OUT_DIR/$OUT_NAME.sha256"
echo "Verify before flashing:  cd $OUT_DIR && sha256sum -c $OUT_NAME.sha256"
echo "Flashing instructions:   image/README.md"
