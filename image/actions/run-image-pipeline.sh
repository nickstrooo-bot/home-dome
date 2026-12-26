#!/usr/bin/env bash
# Home Dome — the image pipeline, run on a GitHub-hosted runner.
#
# This is the rung the build machine at home cannot reach: a
# GitHub runner is an ordinary Linux box with loop devices and
# a package manager, so here the finished image is ASSEMBLED
# (image/build-image.sh, the whole build, nothing skipped) and
# then BOOTED — a real qemu-system machine boot of the
# assembled image, serial console captured, hard timeout — and
# the first-boot markers are read out of the booted disk
# afterwards and asserted one by one.
#
# Outputs, in dist/ at the project root (the workflow uploads
# the whole folder as the run's artifact):
#
#   home-dome-raspios-lite-arm64.img.xz (+ .sha256)
#       the finished, flashable image — the same file
#       build-image.sh produces anywhere.
#   REPORT.txt
#       plain language: every step, every marker FOUND or
#       NOT FOUND in those words, and one verdict line:
#         ASSEMBLED AND BOOTED
#         ASSEMBLED, BOOT FAILED AT <step>
#         ASSEMBLY FAILED AT <step>
#
# The script exits non-zero unless the verdict is ASSEMBLED
# AND BOOTED. A missed marker is a failed run — the report
# says which one, and the workflow still uploads the report
# (and the image, if it got that far) so the failure can be
# read, not guessed at.
#
# The boot runs on a COPY of the assembled image. The artifact
# in dist/ is never the disk that was booted; the copy is the
# snapshot discipline, the same rule the local emulation test
# keeps with its pristine/run pair.
#
# Knobs (seconds / MB, overridable):
#   HOMEDOME_BOOT_TIMEOUT   900   the whole emulated boot
#   HOMEDOME_QEMU_MEM       1024  guest memory
#
# Time budget: prerequisites ~2 min, stock download ~2 min,
# assembly + compression ~10 min, boot up to the timeout.
# Worst case well inside the workflow's 120-minute cap, which
# is itself far inside GitHub's 6-hour job limit.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
DIST="$PROJECT_DIR/dist"
WORK="$(mktemp -d /tmp/homedome-pipeline.XXXXXX)"
REPORT="$DIST/REPORT.txt"
BOOT_TIMEOUT="${HOMEDOME_BOOT_TIMEOUT:-900}"
QEMU_MEM="${HOMEDOME_QEMU_MEM:-1024}"
START=$SECONDS

mkdir -p "$DIST"
: > "$REPORT"

say() { printf '%s\n' "$*" | tee -a "$REPORT"; }
note() { say "  $*"; }

verdict_fail() { # KIND STEP — write the verdict and exit 1
    local kind="$1" step="$2"
    say ""
    say "Verdict: $kind AT $step"
    say "Total time: $((SECONDS - START)) seconds."
    exit 1
}

say "Home Dome image pipeline — assemble, boot, report."
say "Started: $(date -u '+%Y-%m-%d %H:%M UTC') on $(uname -srm)"
say ""

# ---------------------------------------------------------- prereqs

say "Step 1: install the tools (qemu-system, mtools, e2fsprogs)."
if ! sudo apt-get update -qq >>"$REPORT" 2>&1; then
    verdict_fail "ASSEMBLY FAILED" "installing prerequisites (apt-get update)"
fi
if ! sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
        qemu-system-arm mtools e2fsprogs xz-utils curl openssl \
        python3 >>"$REPORT" 2>&1; then
    verdict_fail "ASSEMBLY FAILED" "installing prerequisites (apt-get install)"
fi
for tool in qemu-system-aarch64 mcopy debugfs losetup xz; do
    command -v "$tool" >/dev/null \
        || verdict_fail "ASSEMBLY FAILED" "installing prerequisites ($tool still missing)"
done
note "qemu-system-aarch64, mtools, debugfs, losetup all present."
say ""

# ---------------------------------------------------------- assemble

say "Step 2: assemble the finished image (image/build-image.sh)."
say "This downloads the stock Raspberry Pi OS image, checks it"
say "against the publisher's own SHA-256, lays the Home Dome"
say "payload into it, and compresses the result."
if ! sudo bash "$PROJECT_DIR/image/build-image.sh" >>"$REPORT" 2>&1; then
    verdict_fail "ASSEMBLY FAILED" "assembling the image (build-image.sh — its output is above)"
fi
BUILT_XZ="$PROJECT_DIR/image/dist/home-dome-raspios-lite-arm64.img.xz"
[ -f "$BUILT_XZ" ] \
    || verdict_fail "ASSEMBLY FAILED" "assembling the image (build-image.sh finished but no image appeared)"
cp "$BUILT_XZ" "$DIST/"
cp "$BUILT_XZ.sha256" "$DIST/"
ASSEMBLED_IMG="$PROJECT_DIR/image/.work/home-dome.img"
[ -f "$ASSEMBLED_IMG" ] \
    || verdict_fail "ASSEMBLY FAILED" "assembling the image (the uncompressed assembled image is missing)"
note "assembled: $(du -h "$DIST/home-dome-raspios-lite-arm64.img.xz" | cut -f1) compressed, checksum file alongside."
say ""

# ---------------------------------------------------------- boot copy + kernel

say "Step 3: prepare the boot — a copy of the image, and the"
say "kernel out of it. The artifact itself is never booted."
BOOT_IMG="$WORK/boot.img"
cp "$ASSEMBLED_IMG" "$BOOT_IMG" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "preparing the boot copy"

# Partition table of the assembled image, as start/count pairs.
python3 - "$BOOT_IMG" "$WORK/parts.txt" <<'PYEOF' \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "reading the image's partition table"
import struct, sys
with open(sys.argv[1], "rb") as fh:
    mbr = fh.read(512)
rows = []
for i in range(4):
    e = mbr[446 + i * 16: 446 + (i + 1) * 16]
    if e[4] in (0x0B, 0x0C, 0x0E):      # FAT — the boot partition
        start, count = struct.unpack("<II", e[8:16])
        rows.append(("fat", start, count))
    elif e[4] == 0x83:                   # Linux — the root filesystem
        start, count = struct.unpack("<II", e[8:16])
        rows.append(("linux", start, count))
with open(sys.argv[2], "w") as out:
    for kind, start, count in rows:
        out.write(f"{kind} {start} {count}\n")
if len(rows) != 2:
    sys.exit(1)
PYEOF
FAT_START=$(awk '$1=="fat" {print $2}' "$WORK/parts.txt")
FAT_COUNT=$(awk '$1=="fat" {print $3}' "$WORK/parts.txt")
P2_START=$(awk '$1=="linux" {print $2}' "$WORK/parts.txt")
P2_COUNT=$(awk '$1=="linux" {print $3}' "$WORK/parts.txt")
[ -n "$FAT_START" ] && [ -n "$P2_START" ] \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "reading the image's partition table"

dd if="$BOOT_IMG" of="$WORK/p2.ext4" bs=512 \
    skip="$P2_START" count="$P2_COUNT" status=none \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "carving the root filesystem"
mkdir -p "$WORK/bootfiles"
debugfs -R "rdump /boot $WORK/bootfiles" "$WORK/p2.ext4" >/dev/null 2>&1
# rdump's exact layout under the output dir varies; find the
# files rather than assuming it.
KERNEL="$(find "$WORK/bootfiles" -name 'vmlinuz-*' -type f 2>/dev/null | head -1)"
INITRD="$(find "$WORK/bootfiles" -name 'initrd.img-*' -type f 2>/dev/null | head -1)"
[ -n "$KERNEL" ] && [ -n "$INITRD" ] \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "extracting the kernel and initrd from the image"
rm -f "$WORK/p2.ext4"
note "kernel: $(basename "$KERNEL")"
say ""

# ---------------------------------------------------------- the boot

say "Step 4: boot the assembled image under qemu-system"
say "(budget ${BOOT_TIMEOUT}s; the serial console is watched"
say "while it runs, and the disk is read afterwards)."
SERIAL="$WORK/boot-serial.log"
: > "$SERIAL"
timeout --signal=TERM --kill-after=15 "$BOOT_TIMEOUT" \
    qemu-system-aarch64 \
        -M virt -cpu cortex-a72 -m "$QEMU_MEM" \
        -kernel "$KERNEL" -initrd "$INITRD" \
        -append "root=/dev/vda2 rootwait console=ttyAMA0 earlycon panic=-1" \
        -drive file="$BOOT_IMG",format=raw,if=none,id=hd0,cache=none \
        -device virtio-blk-pci,drive=hd0 \
        -netdev user,id=net0 \
        -device virtio-net-pci,netdev=net0 \
        -nographic -serial file:"$SERIAL" \
        -monitor none -no-reboot &
QPID=$!
PANIC=0
while kill -0 "$QPID" 2>/dev/null; do
    if grep -q "Kernel panic" "$SERIAL" 2>/dev/null; then
        PANIC=1
        kill "$QPID" 2>/dev/null || true
        break
    fi
    sleep 20
done
wait "$QPID" 2>/dev/null
if [ "$PANIC" = "1" ]; then
    verdict_fail "ASSEMBLED, BOOT FAILED" "the kernel boot (panic in the serial log)"
fi
grep -q "Linux version" "$SERIAL" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "the kernel boot (no kernel banner in the serial log)"
note "the kernel booted; the boot window closed and the disk"
note "is now read for first-boot's own account of itself."
say ""

# ---------------------------------------------------------- the evidence

say "Step 5: read the markers out of the booted disk."
dd if="$BOOT_IMG" of="$WORK/p2.ext4" bs=512 \
    skip="$P2_START" count="$P2_COUNT" status=none \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "reading the booted disk"
mkdir -p "$WORK/data-out"
debugfs -R "rdump /opt/home-dome/data $WORK/data-out" \
    "$WORK/p2.ext4" >/dev/null 2>&1
dd if="$BOOT_IMG" of="$WORK/p1.fat" bs=512 \
    skip="$FAT_START" count="$FAT_COUNT" status=none \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "reading the booted disk's boot partition"
mkdir -p "$WORK/bootpart"
mcopy -i "$WORK/p1.fat" -s "::/*" "$WORK/bootpart/" >/dev/null 2>&1 || true

# rdump's layout under the output dir varies; find the files.
FBLOG="$(find "$WORK/data-out" -name 'first-boot.log' -type f 2>/dev/null | head -1)"
DONE_FILE="$(find "$WORK/data-out" -name 'FIRST-BOOT-DONE' -type f 2>/dev/null | head -1)"
CHECK_TXT="$(find "$WORK/data-out" -name 'first-boot-check.txt' -type f 2>/dev/null | head -1)"
[ -n "$CHECK_TXT" ] || CHECK_TXT="$WORK/bootpart/FIRST-BOOT-CHECK.txt"
[ -n "$FBLOG" ] || FBLOG="$WORK/data-out/first-boot.log"
[ -n "$DONE_FILE" ] || DONE_FILE="$WORK/data-out/FIRST-BOOT-DONE"

FOUND=0
MISSING=""
mark() { # NAME FILE PATTERN — or NAME FILE_EXISTS PATH
    local name="$1" mode="$2" target="$3" pattern="${4:-}"
    if [ "$mode" = "grep" ] && [ -f "$target" ] && grep -q "$pattern" "$target"; then
        say "  Marker '$name': FOUND"
        FOUND=$((FOUND + 1))
    elif [ "$mode" = "exists" ] && [ -e "$target" ]; then
        say "  Marker '$name': FOUND"
        FOUND=$((FOUND + 1))
    else
        say "  Marker '$name': NOT FOUND"
        [ -z "$MISSING" ] && MISSING="$name"
    fi
}
mark "first-boot started"    grep   "$FBLOG" "=== home-dome first boot"
mark "install completed"     grep   "$FBLOG" "Installed for"
mark "guardian answers"      grep   "$FBLOG" "the guardian answers"
mark "I am live."            grep   "$CHECK_TXT" "I am live."
mark "first-boot done"       grep   "$FBLOG" "=== home-dome first boot: done ==="
mark "first-boot done file"  exists "$DONE_FILE" ""
say ""
if [ -f "$CHECK_TXT" ]; then
    say "The guardian's own words, from inside the booted image:"
    head -1 "$CHECK_TXT" | sed 's/^/  /'
    say ""
fi

if [ -n "$MISSING" ]; then
    verdict_fail "ASSEMBLED, BOOT FAILED" "first boot (marker '$MISSING' not found — the serial log and the disk were read; the report above says which others were found)"
fi

say "Verdict: ASSEMBLED AND BOOTED"
say "All $FOUND markers found. The finished image is in this"
say "artifact next to this report, with its checksum."
say "Total time: $((SECONDS - START)) seconds."
say ""
say "Not proven by this run: real Pi hardware, the Pi firmware"
say "boot path (this boot used the kernel directly, the way the"
say "local Tier B does), and time spent living with the image."
say "Those are the two-week soak's, and this report does not"
say "claim them."
exit 0
