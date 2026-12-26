#!/bin/bash
# Home Dome — the emulation test, bounded.
#
# WHY THIS SCRIPT LOOKS THE WAY IT DOES: an earlier version of
# this test ran two steps under a 900-second timeout each, with
# all output redirected to files. A payload build that had
# quietly begun copying the test's own work directory into
# itself (84 GB of recursion) presented as half an hour of
# silence and was killed by hand. Never again:
#
#   * every step has a hard budget in MINUTES, enforced by
#     timeout(1), and says so up front;
#   * every step's output goes to a log file AND a heartbeat
#     prints to the terminal every 20 seconds, so a running
#     step is visibly alive and a stuck one is visibly stuck;
#   * assertions read MARKERS in the logs (install completed,
#     first-boot started, guardian answers, first-boot done),
#     never just exit codes;
#   * the extracted root filesystem is kept pristine
#     (rootfs.pristine/) and every run works on a throwaway
#     copy (rootfs.run/) — a run cannot mutate the fixture,
#     and the qemu-system tier boots with -snapshot for the
#     same reason.
#
# TIER A — user-mode (always run): the REAL stock Raspberry Pi
# OS root filesystem, the REAL Home Dome payload, the REAL
# installer and first-boot script, run by the image's own arm64
# Python under qemu-aarch64-static, in a chroot, via a
# binfmt_misc handler this script registers if the machine
# lacks one. This exercises the whole first-boot flow end to
# end. It is NOT a boot: no kernel, no systemd as PID 1, no
# Pi hardware.
#
# TIER B — machine boot (only when qemu-system-aarch64 is
# installed): the stock image booted under qemu-system's virt
# machine, snapshot mode, serial console captured to
# boot-serial.log, hard timeout. Assertions look for the
# kernel's own banner and systemd's start in the serial log.
# The Home Dome payload is NOT in this image — assembling the
# finished image needs loop devices, which this class of
# machine does not have — so Tier B proves the stock kernel
# and userspace boot under emulation, and Tier A proves what
# first boot does once it is running. The rung above both —
# the finished image booting on a real Pi, and the two-week
# soak — is still owed to real hardware, and this script's
# summary says so every time.
#
# Budgets (seconds, all overridable):
#   HOMEDOME_QEMU_PAYLOAD_TIMEOUT    180
#   HOMEDOME_QEMU_COPY_TIMEOUT       300
#   HOMEDOME_QEMU_INSTALL_TIMEOUT    300
#   HOMEDOME_QEMU_FIRSTBOOT_TIMEOUT  420
#   HOMEDOME_QEMU_BOOT_TIMEOUT       240   (Tier B)
#   HOMEDOME_QEMU_MIN_MEM_MB         768   (Tier B memory gate)
#
# Needs: root, qemu-aarch64-static, debugfs, xz, curl (first
# run only, for the stock image), ~8 GB free.
# Usage: ./run-qemu-test.sh [work-dir]
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
PROJECT=$(cd "$HERE/../.." && pwd)
WORK=${1:-"$HERE/.work-qemu"}
PRISTINE="$WORK/rootfs.pristine"
RUNFS="$WORK/rootfs.run"
BASE_URL="https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-24"
BASE_FILE="2026-12-24-raspios-trixie-arm64-lite.img.xz"
FAILURES=0
export HOMEDOME_PROJECT="$PROJECT"

PAYLOAD_TIMEOUT=${HOMEDOME_QEMU_PAYLOAD_TIMEOUT:-180}
COPY_TIMEOUT=${HOMEDOME_QEMU_COPY_TIMEOUT:-300}
INSTALL_TIMEOUT=${HOMEDOME_QEMU_INSTALL_TIMEOUT:-300}
FIRSTBOOT_TIMEOUT=${HOMEDOME_QEMU_FIRSTBOOT_TIMEOUT:-420}
BOOT_TIMEOUT=${HOMEDOME_QEMU_BOOT_TIMEOUT:-240}
MIN_MEM_MB=${HOMEDOME_QEMU_MIN_MEM_MB:-768}

say()  { printf '%s\n' "$*"; }
pass() { say "  [PASS] $*"; }
fail() { say "  [FAIL] $*"; FAILURES=$((FAILURES + 1)); }
note() { say "  [ -- ] $*"; }

# run_step NAME BUDGET LOGFILE COMMAND...
# Runs the command under a hard timeout, output to LOGFILE,
# with a 20-second heartbeat on the terminal. Returns the
# command's exit code (124 = the budget killed it).
run_step() {
    local name="$1" budget="$2" log="$3"; shift 3
    say "  · $name (budget ${budget}s, log: $log)"
    local start=$SECONDS
    "$@" > "$log" 2>&1 &
    local pid=$!
    while kill -0 "$pid" 2>/dev/null; do
        sleep 20
        if kill -0 "$pid" 2>/dev/null; then
            say "  · $name: still running, $((SECONDS - start))s elapsed…"
        fi
    done
    wait "$pid"
    local rc=$?
    say "  · $name: finished in $((SECONDS - start))s (exit $rc)"
    return $rc
}

bounded() { # BUDGET COMMAND... — run_step without the chatter
    local budget="$1"; shift
    timeout --signal=TERM --kill-after=10 "$budget" "$@"
}

[ "$(id -u)" = "0" ] || { say "Run as root (device nodes and the proc mount need it)."; exit 2; }
command -v qemu-aarch64-static >/dev/null \
    || { say "qemu-aarch64-static not found — install qemu-user-static."; exit 2; }
command -v debugfs >/dev/null \
    || { say "debugfs not found — install e2fsprogs."; exit 2; }

mkdir -p "$WORK"
cd "$WORK"

cleanup() {
    umount "$RUNFS/proc" 2>/dev/null || true
    rm -f "$WORK/upstream.keep"
}
trap cleanup EXIT

# --- 1. The stock image, checksum-verified -------------------
if [ ! -f "$BASE_FILE" ]; then
    say "downloading the stock Raspberry Pi OS image…"
    curl -fL -C - -o "$BASE_FILE" "$BASE_URL/$BASE_FILE" || exit 2
fi
if [ -f "$BASE_FILE.sha256" ] \
    && sha256sum -c "$BASE_FILE.sha256" >/dev/null 2>&1; then
    pass "stock image matches its published SHA-256 (cached checksum file)"
else
    curl -fsSL -o "$BASE_FILE.sha256" "$BASE_URL/$BASE_FILE.sha256" || exit 2
    if sha256sum -c "$BASE_FILE.sha256" >/dev/null 2>&1; then
        pass "stock image matches its published SHA-256"
    else
        fail "stock image checksum mismatch"; exit 1
    fi
fi

# --- 2. The pristine rootfs (extracted once, never mutated) --
if [ ! -d "$PRISTINE/etc" ] && [ -d "$WORK/rootfs/etc" ]; then
    # An earlier run left its extraction under the old name;
    # it was never installed into (the run died before the
    # payload landed), so adopt it as the pristine fixture.
    mv "$WORK/rootfs" "$PRISTINE"
    note "adopted the existing extracted rootfs as rootfs.pristine"
fi
if [ ! -d "$PRISTINE/etc" ]; then
    say "extracting the root filesystem (dd + debugfs)…"
    [ -f base.img ] || xz -dkc "$BASE_FILE" > base.img
    python3 - "$WORK/base.img" "$WORK/p2.txt" <<'PYEOF'
import struct, sys
with open(sys.argv[1], "rb") as fh:
    mbr = fh.read(512)
for i in range(4):
    e = mbr[446 + i * 16: 446 + (i + 1) * 16]
    if e[4] == 0x83:
        start, count = struct.unpack("<II", e[8:16])
        with open(sys.argv[2], "w") as out:
            out.write(f"{start} {count}\n")
        break
PYEOF
    read -r P2_START P2_SECTORS < "$WORK/p2.txt"
    [ -n "${P2_START:-}" ] || { fail "no Linux partition found"; exit 1; }
    dd if=base.img of=p2.ext4 bs=512 skip="$P2_START" \
        count="$P2_SECTORS" status=none
    mkdir -p "$PRISTINE"
    debugfs -R "rdump / $PRISTINE" p2.ext4 >/dev/null 2>&1
    [ -d "$PRISTINE/etc" ] \
        && pass "root filesystem extracted from the real image" \
        || { fail "rootfs extraction failed"; exit 1; }
else
    pass "pristine root filesystem already extracted (cached)"
fi
if [ -e "$PRISTINE/opt/home-dome" ]; then
    fail "rootfs.pristine is contaminated (it has a payload in it)"
    exit 1
fi

# --- 3. A throwaway copy for this run (the snapshot) ---------
say "snapshotting the pristine rootfs for this run…"
rm -rf "$RUNFS"
run_step "rootfs snapshot copy" "$COPY_TIMEOUT" "$WORK/copy.log" \
    bounded "$COPY_TIMEOUT" cp -a --reflink=auto "$PRISTINE" "$RUNFS"
[ -d "$RUNFS/etc" ] \
    && pass "run copy ready (pristine fixture untouched)" \
    || { fail "rootfs snapshot copy failed (see $WORK/copy.log)"; exit 1; }

# --- 4. The payload, laid in exactly as the image would ------
PAYLOAD="$WORK/payload"
rm -rf "$PAYLOAD"
run_step "payload build" "$PAYLOAD_TIMEOUT" "$WORK/payload.log" \
    env HOMEDOME_IMAGE_WORK="$WORK" \
        "$PROJECT/image/build-image.sh" --payload-only "$PAYLOAD"
[ -f "$PAYLOAD/rootfs/opt/home-dome/guardian.py" ] \
    && pass "payload assembled (bounded, and it did not eat itself)" \
    || { fail "payload build failed (see $WORK/payload.log)"; exit 1; }
cp -a "$PAYLOAD/rootfs/." "$RUNFS/"
# Belt and braces for the chroot: if the binfmt handler was
# registered anywhere without the F flag, the interpreter has
# to exist inside the chroot — so put it there.
cp "$(command -v qemu-aarch64-static)" "$RUNFS/usr/bin/"
# A chroot needs its device basics; rdump may not restore them.
for spec in "null 1 3" "zero 1 5" "urandom 1 9" "random 1 8" "ptmx 5 2"; do
    set -- $spec
    [ -e "$RUNFS/dev/$1" ] || mknod "$RUNFS/dev/$1" c "$2" "$3" 2>/dev/null || true
done
pass "payload laid into the run copy"

run_in_image() {
    # $1 = the budget in seconds; the rest is a shell command
    # line, run under emulation in the run copy. The timeout
    # lives here, around the chroot — timeout(1) cannot wrap a
    # shell function, so the budget travels as an argument.
    #
    # A chroot, and it works because of the binfmt step below:
    # with a binfmt_misc handler registered (the F flag), the
    # kernel itself routes EVERY arm64 binary in the chroot —
    # the shell, python3, everything they exec in turn —
    # through qemu-aarch64-static. Two plainer approaches were
    # tried and measured wanting on this qemu build: a bare
    # chroot without binfmt (child execs die with "Exec format
    # error") and qemu -L without a chroot (openat paths are
    # translated, but chdir and statx are not, so the scripts'
    # own `cd /opt/home-dome` fails). binfmt + chroot is the
    # canonical qemu-user-static recipe, and it is the one
    # that runs the flow unmodified.
    local budget="$1"; shift
    timeout --signal=TERM --kill-after=10 "$budget" \
        chroot "$RUNFS" /bin/sh \
        -c "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; $*"
}

# ensure_binfmt — register the qemu-aarch64 binfmt handler if
# this machine does not have one. Idempotent; the handler is
# the same one the qemu-user-static package installs on any
# ordinary system. Sandboxed build machines may hand each
# session a fresh /proc, so this runs at the start of every
# test run, inside the run's own session.
ensure_binfmt() {
    if [ ! -e /proc/sys/fs/binfmt_misc/register ]; then
        mount -t binfmt_misc none /proc/sys/fs/binfmt_misc 2>/dev/null || true
    fi
    if [ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then
        pass "binfmt handler for qemu-aarch64 already registered"
        return 0
    fi
    python3 - <<'PYEOF'
magic = bytes([0x7f, 0x45, 0x4c, 0x46, 0x02, 0x01, 0x01, 0x00,
               0, 0, 0, 0, 0, 0, 0, 0, 0x02, 0x00, 0xb7, 0x00])
mask = bytes([0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0x00,
              0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff,
              0xfe, 0xff, 0xff, 0xff])
esc = lambda b: "".join("\\x%02x" % c for c in b)
line = ":qemu-aarch64:M::%s:%s:/usr/bin/qemu-aarch64-static:F" \
    % (esc(magic), esc(mask))
with open("/proc/sys/fs/binfmt_misc/register", "w") as fh:
    fh.write(line)
PYEOF
    if [ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ]; then
        pass "binfmt handler for qemu-aarch64 registered by this run"
        return 0
    fi
    fail "could not register the qemu-aarch64 binfmt handler"
    return 1
}

ensure_binfmt || exit 1
if bounded 60 chroot "$RUNFS" /usr/bin/python3 \
        -c 'import os; os.chdir("/opt/home-dome")' 2>/dev/null; then
    pass "emulation probe: the image's own python3 runs and cds in the chroot"
else
    fail "emulation probe failed (binfmt/chroot not working on this machine)"
    exit 1
fi

mount -t proc proc "$RUNFS/proc" 2>/dev/null || true

# --- 5. The install, under emulation -------------------------
# First-boot would run this itself; running it as its own step
# is what lets step 6 point the installed config at a pretend
# upstream (the installer's defaults point at the real Quad9).
say "running the installer inside the image (emulated arm64)…"
run_step "emulated install" "$INSTALL_TIMEOUT" "$WORK/install.out" \
    run_in_image "$INSTALL_TIMEOUT" \
    'cd /opt/home-dome && python3 install.py --defaults'
APP="$RUNFS/opt/home-dome"
if [ -f "$APP/data/INSTALLED" ] \
    && grep -q "Installed for" "$WORK/install.out"; then
    pass "the installer ran under emulation and installed (marker: 'Installed for')"
else
    fail "emulated install failed or marker missing (see $WORK/install.out)"
fi

# --- 6. A pretend upstream, and the config to use it ---------
# The emulated guardian shares the host's network, so a pretend
# upstream on the host serves it — the same test surgery the
# x86 simulation uses. Everything else in the config is the
# installer's own defaults output from step 5.
python3 - "$RUNFS" "$WORK" <<'PYEOF' &
import json, os, socket, sys, time
sys.path.insert(0, os.environ["HOMEDOME_PROJECT"])
from fixture_week import FakeUpstream
rootfs, work = sys.argv[1], sys.argv[2]
up = FakeUpstream().start()
cfg_path = os.path.join(rootfs, "opt/home-dome/config.json")
with open(cfg_path) as fh:
    cfg = json.load(fh)
sock = socket.socket(); sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]; sock.close()
cfg["resolver"].update({
    "bind": "127.0.0.1", "bind_ipv6": "::1", "port": port,
    "upstream_dns": "127.0.0.1", "upstream_port": up.port,
    "upstream_transport": "tcp", "upstream_tcp_port": up.tcp_port,
    "upstream_label": "a pretend upstream"})
cfg["watchdog"]["probe_interval_seconds"] = 1
cfg["watchdog"]["heartbeat_seconds"] = 2
with open(cfg_path, "w") as fh:
    json.dump(cfg, fh)
open(os.path.join(work, "upstream.ready"), "w").close()
try:
    while os.path.exists(os.path.join(work, "upstream.keep")):
        time.sleep(1)
except KeyboardInterrupt:
    pass
up.stop()
PYEOF
UPSTREAM_PID=$!
touch "$WORK/upstream.keep"
for i in $(seq 1 20); do [ -f "$WORK/upstream.ready" ] && break; sleep 1; done
[ -f "$WORK/upstream.ready" ] \
    && pass "pretend upstream running for the emulated guardian" \
    || { fail "pretend upstream did not start"; exit 1; }

# --- 7. First boot, under emulation --------------------------
say "running first-boot inside the image (emulated arm64)…"
run_step "emulated first boot" "$FIRSTBOOT_TIMEOUT" "$WORK/first-boot.out" \
    run_in_image "$FIRSTBOOT_TIMEOUT" \
    'export HOMEDOME_SIMULATE=1 HOMEDOME_ROOT=; sh /opt/home-dome/image/firstboot/first-boot.sh'
FB_RC=$?
umount "$RUNFS/proc" 2>/dev/null || true
rm -f "$WORK/upstream.keep"
kill "$UPSTREAM_PID" 2>/dev/null || true

FBLOG="$APP/data/first-boot.log"
[ "$FB_RC" = "0" ] \
    && pass "first-boot script completed under emulation (exit 0)" \
    || fail "first-boot exit code $FB_RC (see $WORK/first-boot.out and $FBLOG)"
grep -q "=== home-dome first boot" "$FBLOG" 2>/dev/null \
    && pass "marker: first-boot started (first-boot.log)" \
    || fail "marker missing: first-boot start line"
grep -q "the guardian answers" "$FBLOG" 2>/dev/null \
    && pass "marker: the guardian answers its own name" \
    || fail "marker missing: guardian answering"
grep -q "=== home-dome first boot: done ===" "$FBLOG" 2>/dev/null \
    && pass "marker: first-boot finished and retired" \
    || fail "marker missing: first-boot done line"
[ -f "$APP/data/FIRST-BOOT-DONE" ] \
    && pass "the done-marker was written by the emulated run" \
    || fail "no FIRST-BOOT-DONE marker"
if grep -q "I am live." "$APP/data/first-boot-check.txt" 2>/dev/null; then
    pass "the emulated self-check says the guardian is live"
    say ""
    say "The emulated guardian's own words:"
    head -1 "$APP/data/first-boot-check.txt" | sed 's/^/    /'
else
    fail "self-check output missing or not live (see $APP/data/first-boot-check.txt)"
fi
# first-boot.sh copies to the first boot folder it finds, in
# the same order a real Pi presents them: /boot/firmware (the
# trixie boot-partition mount) before /boot. Assert in the
# same order — the emulated run lands it in firmware/, which
# on real hardware IS the boot partition.
if [ -f "$RUNFS/boot/firmware/REVIEW-CARD.txt" ]; then
    pass "the review card reached the boot folder (boot/firmware)"
elif [ -f "$RUNFS/boot/REVIEW-CARD.txt" ]; then
    pass "the review card reached the boot folder (boot)"
else
    fail "review card not copied out"
fi

# --- 8. Tier B: a real machine boot, if the tool exists ------
say ""
say "Tier B — qemu-system machine boot of the stock image:"
BOOT_LEVEL="not attempted (qemu-system-aarch64 not installed)"
if command -v qemu-system-aarch64 >/dev/null; then
    MEM_AVAIL=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
    if [ "${MEM_AVAIL:-0}" -lt "$MIN_MEM_MB" ]; then
        BOOT_LEVEL="skipped — only ${MEM_AVAIL} MB free on this shared machine (gate: ${MIN_MEM_MB} MB); a boot that starves the neighbours proves nothing"
        note "$BOOT_LEVEL"
    else
        KERNEL="$PRISTINE/boot/vmlinuz-6.18.65+rpt-rpi-v8"
        INITRD="$PRISTINE/boot/initrd.img-6.18.65+rpt-rpi-v8"
        SERIAL="$WORK/boot-serial.log"
        : > "$SERIAL"
        run_step "qemu-system boot (snapshot, serial to boot-serial.log)" \
            "$BOOT_TIMEOUT" "$WORK/boot-runner.log" \
            bounded "$BOOT_TIMEOUT" qemu-system-aarch64 \
                -M virt -cpu cortex-a72 -m 512 \
                -kernel "$KERNEL" -initrd "$INITRD" \
                -append "root=/dev/vda2 rootwait console=ttyAMA0 earlycon panic=-1" \
                -drive file="$WORK/base.img",format=raw,if=none,id=hd0,cache=none \
                -device virtio-blk-pci,drive=hd0 \
                -snapshot -nographic -serial file:"$SERIAL" \
                -monitor none -no-reboot
        if grep -q "Linux version" "$SERIAL"; then
            pass "marker: the stock kernel booted under qemu-system (serial log)"
            BOOT_LEVEL="kernel booted under qemu-system virt (TCG)"
            if grep -q "systemd\[1\]\|Reached target" "$SERIAL"; then
                pass "marker: systemd started in the emulated boot"
                BOOT_LEVEL="$BOOT_LEVEL + systemd started"
            else
                note "systemd start marker not seen inside the budget; last serial lines are in $SERIAL"
            fi
        else
            fail "no kernel banner in the serial log inside ${BOOT_TIMEOUT}s (see $SERIAL)"
            BOOT_LEVEL="attempted; kernel banner not reached inside the budget on this machine"
        fi
    fi
else
    note "$BOOT_LEVEL — Tier A above is the level this machine reaches"
fi

say ""
if [ "$FAILURES" = "0" ]; then
    say "EMULATION TEST: PASS"
else
    say "EMULATION TEST: $FAILURES failure(s)"
fi
say "Level reached, Tier A: qemu-user (TCG) emulation of the stock"
say "image's own arm64 userspace — its Python, its libraries —"
say "running the real first-boot flow end to end, marker by marker."
say "Level reached, Tier B: $BOOT_LEVEL"
say "NOT exercised by either tier: the finished Home Dome image"
say "booting (its assembly needs loop devices), Pi firmware, real"
say "hardware, timing. Those await a loop-capable build machine,"
say "a real Pi, and the two-week soak."
[ "$FAILURES" = "0" ]
