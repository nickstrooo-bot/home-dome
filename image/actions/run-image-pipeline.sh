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
# THE STAND-IN KERNEL. Run #1 assembled the image cleanly and
# then proved a hard fact: the stock Raspberry Pi kernel,
# booted directly on qemu's generic `virt` machine, produces
# no serial output at all — Pi kernels are built for Pi
# hardware and commonly stay silent on the generic machine.
# So the boot below uses the standard stand-in recipe: a
# GENERIC arm64 kernel — Debian's cloud flavour for trixie,
# the release the image's own userspace is built from, a
# kernel made to run on virtual machines — plus a small
# hand-built initramfs that loads the virtio disk driver from
# that kernel's own modules and hands over to the image's
# REAL root filesystem. The stand-in kernel's modules are also
# copied into the boot copy (never the artifact), so the
# booted system's own module loader finds a matching set.
# The Pi's own kernel stays untouched inside the image,
# exactly as it will boot on real hardware; what this run
# proves is the filesystem, the first boot, and the guardian —
# and the report's closing lines say so, in those words.
#
# Run #2 taught the boot manners it was missing: its initramfs
# shipped an empty /dev, so the kernel could not open a console
# for PID 1 and the stand-in init ran mute — every message
# unwritten, its failure shell dead on arrival, the guest gone
# inside one watcher sleep with the serial log discarded. The
# initramfs now carries static console nodes and re-attaches
# its stdio, failure inside the init ends in a spoken FAILED
# and a power-off instead of a shell nobody can hear, and the
# serial log's tail is part of the report, read again after
# QEMU exits as well as during the boot. Run #3's preserved
# log then named the deeper fault the mute init had hidden:
# the initramfs's "busybox" was the package's initramfs-tools
# hook TEXT file, picked by a bare find -name, and the kernel
# refused /init with ENOEXEC. The binary is now named by its
# exact path and checked to be an arm64 ELF before it ships.
# Run #4 then booted the whole system: first boot ran end to
# end and five of six markers were found — but one of the five
# was a false positive (the 'guardian answers' marker matched
# the review card's text, which the installer prints into the
# same log), and the honest failure underneath it was timing:
# the image's two duelling wait-online services held
# network-online for most of the window, so the guardian was
# only started after the self-check had already asked. The
# marker is now anchored to first boot's own line, the boot
# copy masks the unbounded networkd waiter, and first boot's
# log and the self-check's account ride in the report in full.
#
# Knobs (seconds / MB, overridable):
#   HOMEDOME_BOOT_TIMEOUT   900   the whole emulated boot
#   HOMEDOME_QEMU_MEM       2048  guest memory
#   HOMEDOME_DEBIAN_RELEASE trixie  the Debian release whose
#                                 cloud kernel stands in (the
#                                 image's userspace is trixie)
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
QEMU_MEM="${HOMEDOME_QEMU_MEM:-2048}"
DEBIAN_RELEASE="${HOMEDOME_DEBIAN_RELEASE:-trixie}"
DEBIAN_MIRROR="https://deb.debian.org/debian"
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

say "Step 1: install the tools (qemu-system, mtools, e2fsprogs,"
say "cpio, kmod, gpgv)."
if ! sudo apt-get update -qq >>"$REPORT" 2>&1; then
    verdict_fail "ASSEMBLY FAILED" "installing prerequisites (apt-get update)"
fi
if ! sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
        qemu-system-arm mtools e2fsprogs xz-utils curl openssl \
        python3 cpio kmod gpgv dpkg >>"$REPORT" 2>&1; then
    verdict_fail "ASSEMBLY FAILED" "installing prerequisites (apt-get install)"
fi
for tool in qemu-system-aarch64 mcopy debugfs losetup xz cpio depmod gpgv dpkg-deb; do
    command -v "$tool" >/dev/null \
        || verdict_fail "ASSEMBLY FAILED" "installing prerequisites ($tool still missing)"
done
note "qemu-system-aarch64, mtools, debugfs, losetup, cpio,"
note "depmod, gpgv all present."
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

say "Step 3: prepare the boot — a copy of the image, and a"
say "stand-in kernel to boot it with. The artifact itself is"
say "never booted, and its own Pi kernel is never touched:"
say "Run #1 proved the Pi kernel stays silent on the generic"
say "virt machine, so a generic kernel stands in (see below)."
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

# --- the stand-in kernel, fetched and checked ----------------
# Debian's cloud-flavour arm64 kernel for the same release the
# image's userspace is built from: a generic kernel made for
# virtual machines (virtio host, ext4 and the virt serial
# console built in; the virtio disk/network drivers ship as
# its modules). The fetch is verified the way the stock image
# is: the release file is checked against Debian's own archive
# keyring (fetched over HTTPS — the same bootstrap trust as
# any first key fetch), the package index against the release
# file, and each package against the index.
say ""
say "Step 3b: fetch the stand-in kernel (Debian $DEBIAN_RELEASE"
say "cloud arm64 — a generic kernel built for virtual machines)"
say "and the small initramfs that hands it the real root"
say "filesystem."
KD="$WORK/kernel"
mkdir -p "$KD"
KEYDEB="$(curl -fsSL "$DEBIAN_MIRROR/pool/main/d/debian-archive-keyring/" \
    | grep -oE 'debian-archive-keyring_[0-9][^"]*_all\.deb' \
    | sort -uV | tail -1)"
[ -n "$KEYDEB" ] \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the Debian keyring package could not be named)"
curl -fsSL -o "$KD/keyring.deb" \
    "$DEBIAN_MIRROR/pool/main/d/debian-archive-keyring/$KEYDEB" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the Debian keyring download failed)"
dpkg-deb -x "$KD/keyring.deb" "$KD/keyring-x" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the keyring package did not unpack)"
curl -fsSL -o "$KD/InRelease" \
    "$DEBIAN_MIRROR/dists/$DEBIAN_RELEASE/InRelease" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the release file download failed)"
gpgv --keyring "$KD/keyring-x/usr/share/keyrings/debian-archive-keyring.gpg" \
    "$KD/InRelease" >>"$REPORT" 2>&1 \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the release file's signature did not verify)"
curl -fsSL -o "$KD/Packages.xz" \
    "$DEBIAN_MIRROR/dists/$DEBIAN_RELEASE/main/binary-arm64/Packages.xz" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the package index download failed)"
python3 - "$KD" <<'PYEOF' \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the package index did not match the signed release file)"
import hashlib, lzma, re, sys
kd = sys.argv[1]
rel = open(f"{kd}/InRelease", encoding="utf-8", errors="replace").read()
m = re.search(r"^ ([0-9a-f]{64}) +\d+ main/binary-arm64/Packages\.xz$",
              rel, re.M)
if not m:
    sys.exit(1)
raw = open(f"{kd}/Packages.xz", "rb").read()
if hashlib.sha256(raw).hexdigest() != m.group(1):
    sys.exit(1)
pkgs = lzma.decompress(raw).decode("utf-8", "replace")
stanzas = {}
cur = {}
for line in pkgs.splitlines():
    if not line:
        if "Package" in cur:
            stanzas[cur["Package"]] = cur
        cur = {}
        continue
    if line[0] == " ":
        continue
    k, _, v = line.partition(": ")
    cur[k.strip()] = v.strip()
if "Package" in cur:
    stanzas[cur["Package"]] = cur
meta = stanzas.get("linux-image-cloud-arm64")
if not meta:
    sys.exit(1)
kpkg_name = meta.get("Depends", "").split()[0]
kpkg = stanzas.get(kpkg_name)
bb = stanzas.get("busybox-static")
if not kpkg or not bb:
    sys.exit(1)
with open(f"{kd}/fetch.txt", "w") as fh:
    fh.write(f"KERNEL_PKG={kpkg_name}\n")
    fh.write(f"KERNEL_FILE={kpkg['Filename']}\n")
    fh.write(f"KERNEL_SHA256={kpkg['SHA256']}\n")
    fh.write(f"BUSYBOX_FILE={bb['Filename']}\n")
    fh.write(f"BUSYBOX_SHA256={bb['SHA256']}\n")
PYEOF
# shellcheck disable=SC1091
. "$KD/fetch.txt"
curl -fsSL -o "$KD/kernel.deb" "$DEBIAN_MIRROR/$KERNEL_FILE" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the kernel package download failed)"
curl -fsSL -o "$KD/busybox.deb" "$DEBIAN_MIRROR/$BUSYBOX_FILE" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the busybox package download failed)"
(cd "$KD" && printf '%s  kernel.deb\n%s  busybox.deb\n' \
    "$KERNEL_SHA256" "$BUSYBOX_SHA256" | sha256sum -c - >>"$REPORT" 2>&1) \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (a package did not match the signed index)"
dpkg-deb -x "$KD/kernel.deb" "$KD/kernel-x" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the kernel package did not unpack)"
dpkg-deb -x "$KD/busybox.deb" "$KD/busybox-x" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the busybox package did not unpack)"
KERNEL="$(find "$KD/kernel-x/boot" -name 'vmlinuz-*' -type f | head -1)"
# Name the busybox binary exactly: usr/bin/busybox in its
# package. A bare `find -name busybox` also matches the
# package's initramfs-tools hook file — a text file that only
# mentions busybox — and Runs #2 and #3 both shipped that text
# file as the initramfs's interpreter. The kernel's answer was
# in Run #3's serial log: "Failed to execute /init (error -8)"
# — ENOEXEC — and "No working init found."
BUSYBOX_BIN="$KD/busybox-x/usr/bin/busybox"
[ -n "$KERNEL" ] && [ -f "$KERNEL" ] && [ -f "$BUSYBOX_BIN" ] \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (kernel or busybox missing after unpacking)"
python3 - "$BUSYBOX_BIN" <<'PYEOF' \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (the busybox chosen for the initramfs is not an arm64 ELF binary)"
import struct, sys
with open(sys.argv[1], "rb") as fh:
    head = fh.read(20)
if head[:4] != b"\x7fELF" or struct.unpack("<H", head[18:20])[0] != 183:
    sys.exit(1)
PYEOF
KVER="$(basename "$KERNEL" | sed 's/^vmlinuz-//')"
MODSRC="$KD/kernel-x/usr/lib/modules/$KVER"
[ -d "$MODSRC" ] \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "fetching the stand-in kernel (its module tree is missing)"
note "stand-in kernel: $KERNEL_PKG ($KVER), signature-checked"
note "against Debian's signed package index."
say ""

# --- its modules, in a form a minimal initramfs can load ----
# Debian ships its modules xz-compressed; the tiny module
# loader in the initramfs cannot unpack those, so every module
# is decompressed to a plain .ko here (the signature lives
# inside the .ko and survives) and the module index is
# regenerated over the plain files. One staging tree serves
# both the initramfs and the boot copy's root filesystem.
MODSTAGE="$WORK/modstage"
mkdir -p "$MODSTAGE/usr/lib/modules"
cp -a "$MODSRC" "$MODSTAGE/usr/lib/modules/"
find "$MODSTAGE" -name '*.ko.xz' | while IFS= read -r f; do
    xz -dk "$f"
done
find "$MODSTAGE" -name '*.ko.xz' -delete
ln -sfn usr/lib "$MODSTAGE/lib"
depmod -b "$MODSTAGE" "$KVER" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "preparing the stand-in kernel's modules (depmod failed)"

# --- the initramfs -------------------------------------------
# Busybox, the stand-in kernel's modules, and one small init:
# load the virtio disk driver, wait for the root partition,
# mount the image's REAL root filesystem, hand over to its
# real init. If the mount fails the init says so on the
# console in plain words and drops to a shell — the serial log
# carries it, and the boot step below treats that sentence as
# the failure it is.
IRD="$WORK/initramfs"
mkdir -p "$IRD/bin" "$IRD/proc" "$IRD/sys" "$IRD/dev" \
         "$IRD/newroot" "$IRD/usr/lib/modules"
cp "$BUSYBOX_BIN" "$IRD/bin/busybox"
chmod +x "$IRD/bin/busybox"
# Static console nodes in the cpio. The kernel opens
# /dev/console for PID 1 out of the initramfs itself, before
# the init mounts anything — an empty /dev (Run #2) leaves
# PID 1 mute, its streams closed from birth. mknod needs root;
# cpio archives the nodes as they stand.
sudo mknod -m 600 "$IRD/dev/console" c 5 1 \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "building the stand-in initramfs (the static console node could not be made)"
sudo mknod -m 666 "$IRD/dev/null" c 1 3 \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "building the stand-in initramfs (the static null node could not be made)"
cp -a "$MODSTAGE/usr/lib/modules/$KVER" "$IRD/usr/lib/modules/"
ln -sfn usr/lib "$IRD/lib"
cat > "$IRD/init" <<'INITEOF'
#!/bin/busybox sh
/bin/busybox --install -s /bin
# The console comes first. The kernel opens /dev/console for
# PID 1 out of the initramfs itself, before any mount — and
# Run #2's initramfs shipped an empty /dev, so its PID 1 ran
# with all three standard streams closed: every line below
# would have died unheard, and the failure shell with it. The
# cpio now carries static console/null nodes, and stdio is
# re-attached from the freshly mounted devtmpfs besides.
mount -t devtmpfs devtmpfs /dev 2>/dev/null || true
exec </dev/console >/dev/console 2>&1
echo "stand-in init: a generic kernel is booting the image's"
echo "stand-in init: real root filesystem (the Pi kernel is"
echo "stand-in init: not used under emulation, by design)"
mount -t proc proc /proc
mount -t sysfs sysfs /sys
ROOTDEV=/dev/vda2
for p in $(cat /proc/cmdline); do
    case "$p" in root=*) ROOTDEV="${p#root=}" ;; esac
done
modprobe virtio_blk || \
    echo "stand-in init: modprobe virtio_blk said no; looking anyway"
n=0
while [ ! -b "$ROOTDEV" ] && [ "$n" -lt 30 ]; do
    sleep 1
    n=$((n + 1))
done
fail() {
    echo "stand-in init: FAILED — $1"
    echo "stand-in init: what the initramfs can see:"
    ls -l /dev/vd* /newroot 2>&1
    sync
    sleep 5
    poweroff -f
    exec sh
}
if [ ! -b "$ROOTDEV" ]; then
    fail "the root device $ROOTDEV never appeared."
fi
echo "stand-in init: root device $ROOTDEV is present."
if ! mount -t ext4 "$ROOTDEV" /newroot \
        && ! mount "$ROOTDEV" /newroot; then
    fail "the root filesystem at $ROOTDEV could not be mounted."
fi
echo "stand-in init: mounted $ROOTDEV — switching to the"
echo "stand-in init: image's real init now."
if [ ! -e /newroot/sbin/init ]; then
    fail "/newroot/sbin/init does not exist."
fi
mount -o move /dev /newroot/dev 2>/dev/null || true
mount -o move /proc /newroot/proc 2>/dev/null || true
mount -o move /sys /newroot/sys 2>/dev/null || true
exec switch_root -c /dev/console /newroot /sbin/init
fail "switch_root did not take over."
INITEOF
chmod +x "$IRD/init"
INITRD="$WORK/initramfs.cpio.gz"
(cd "$IRD" && find . -print0 | cpio --null -o -H newc --quiet \
    | gzip -9 > "$INITRD") \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "building the stand-in initramfs"
note "initramfs built: the stand-in kernel's own modules and a"
note "busybox init that mounts the real root filesystem."
say ""

# --- the boot copy gets the stand-in kernel's modules --------
# The booted system's module loader looks for modules matching
# the RUNNING kernel; the image ships the Pi kernel's set, so
# under the stand-in kernel nothing would load (the boot
# partition's vfat, for one). The boot copy — never the
# artifact — receives the stand-in kernel's matching modules,
# so in-guest module loading works exactly as it will on the
# Pi, where kernel and modules match by construction.
say "Step 3c: give the boot copy (never the artifact) the"
say "stand-in kernel's matching modules, so the booted system's"
say "own module loader works under the stand-in kernel."
LOOP=""
MNT_ROOT="$WORK/mnt-root"
cleanup_mount() {
    mountpoint -q "$MNT_ROOT" && sudo umount "$MNT_ROOT" || true
    [ -n "$LOOP" ] && sudo losetup -d "$LOOP" 2>/dev/null || true
}
trap cleanup_mount EXIT
LOOP="$(sudo losetup -fP --show "$BOOT_IMG" 2>/dev/null)" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "giving the boot copy the stand-in kernel's modules (no loop device)"
mkdir -p "$MNT_ROOT"
sudo mount "${LOOP}p2" "$MNT_ROOT" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "giving the boot copy the stand-in kernel's modules (the root partition did not mount)"
sudo mkdir -p "$MNT_ROOT/usr/lib/modules"
sudo cp -a "$MODSTAGE/usr/lib/modules/$KVER" "$MNT_ROOT/usr/lib/modules/" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "giving the boot copy the stand-in kernel's modules (the copy failed)"
# The boot copy also masks the one boot brake the emulator
# cannot outwait: systemd-networkd-wait-online, an unbounded
# wait for a network manager this image does not use (its link
# belongs to NetworkManager). Under emulation it held
# network-online — and with it the first boot and the
# guardian's own start — for most of Run #4's window; the
# self-check asked before the guardian had ever been started
# and got the honest answer "not answering". Boot copy only:
# the artifact keeps the stock unit set, and on a real Pi,
# with a real link, the wait is seconds and harmless.
sudo ln -sf /dev/null \
    "$MNT_ROOT/etc/systemd/system/systemd-networkd-wait-online.service" \
    || verdict_fail "ASSEMBLED, BOOT FAILED" "giving the boot copy the stand-in kernel's modules (masking the networkd wait-online brake failed)"
sync
cleanup_mount
trap - EXIT
note "boot copy carries modules for $KVER; the artifact in"
note "dist/ is byte-for-byte what build-image.sh produced."
say ""

# ---------------------------------------------------------- the boot

say "Step 4: boot the assembled image under qemu-system —"
say "the stand-in kernel, the image's real root filesystem"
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
INITFAIL=0
while kill -0 "$QPID" 2>/dev/null; do
    if grep -q "Kernel panic" "$SERIAL" 2>/dev/null; then
        PANIC=1
        kill "$QPID" 2>/dev/null || true
        break
    fi
    if grep -q "stand-in init: FAILED" "$SERIAL" 2>/dev/null; then
        INITFAIL=1
        kill "$QPID" 2>/dev/null || true
        break
    fi
    sleep 20
done
wait "$QPID" 2>/dev/null
# The guest's own words are evidence — keep them. Run #2's
# serial log died with its runner, so its failure could only
# be reconstructed, never read. From here on the tail of the
# log is part of this report whatever happens, and the panic /
# FAILED checks run again now QEMU has exited: a failure fast
# enough to live and die inside one 20-second watcher sleep
# is invisible to the loop above.
SERIAL_LINES="$(wc -l < "$SERIAL")"
say ""
say "The tail of the guest's serial log ($SERIAL_LINES lines"
say "in all; the last 1200 lines are part of this report):"
tail -n 1200 "$SERIAL" | sed 's/^/  | /' | tee -a "$REPORT" >/dev/null
if [ "$PANIC" = "1" ] || grep -q "Kernel panic" "$SERIAL" 2>/dev/null; then
    verdict_fail "ASSEMBLED, BOOT FAILED" "the kernel boot (panic in the serial log — its tail is above)"
fi
if [ "$INITFAIL" = "1" ] || grep -q "stand-in init: FAILED" "$SERIAL" 2>/dev/null; then
    verdict_fail "ASSEMBLED, BOOT FAILED" "the stand-in init (its FAILED line is in the serial log above)"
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
mark "guardian answers"      grep   "$FBLOG" "^the guardian answers$"
mark "I am live."            grep   "$CHECK_TXT" "I am live."
mark "first-boot done"       grep   "$FBLOG" "=== home-dome first boot: done ==="
mark "first-boot done file"  exists "$DONE_FILE" ""
say ""
# The first boot's own witnesses, in full — they are small,
# and a run that fails without them can only be guessed at
# (Run #4's could be read only in fragments).
if [ -f "$FBLOG" ]; then
    say "First boot's own log, in full:"
    sed 's/^/  /' "$FBLOG" | tee -a "$REPORT" >/dev/null
    say ""
fi
if [ -f "$CHECK_TXT" ]; then
    say "The self-check's full account:"
    sed 's/^/  /' "$CHECK_TXT" | tee -a "$REPORT" >/dev/null
    say ""
fi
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
say "Not proven by this run: real Pi hardware, and the Pi's"
say "own boot path. The emulator booted a stand-in generic"
say "kernel (Debian's cloud kernel, built for virtual machines)"
say "against the image's real root filesystem; the Pi-specific"
say "kernel and firmware path inside the image are untouched"
say "and are proven only on real hardware. Time spent living"
say "with the image is likewise unproven — those are the"
say "two-week soak's, and this report does not claim them."
exit 0
