# The emulation test — testing the image without a Pi

`run-qemu-test.sh` exists so the image's first boot can be
*exercised*, not just read, on a machine with no Pi attached.
It is built to be impossible to hang silently: a previous
version let a payload build copy the test's own work
directory into itself (84 GB of recursion) behind a
900-second timeout with the output sent to a file, and
presented as half an hour of silence. This version gives
every step a hard budget in minutes, prints a heartbeat
every 20 seconds while a step runs, asserts on markers in
the logs, and works on a throwaway copy of the root
filesystem so a run cannot mutate the fixture.

## What it does — Tier A (user mode, always run)

1. Verifies the stock Raspberry Pi OS Lite image against its
   published SHA-256 (a cached checksum file is used when it
   verifies, so a flaky network cannot fail a cached run).
2. Keeps the extracted arm64 root filesystem pristine
   (`rootfs.pristine/`) and snapshots it to `rootfs.run/`
   for the run — the snapshot discipline, at file level.
3. Builds the real Home Dome payload with
   `../build-image.sh --payload-only` and lays it into the
   run copy, exactly as the image build assembles it.
4. Registers a `binfmt_misc` handler for qemu-aarch64 if the
   machine lacks one (the same handler the qemu-user-static
   package installs anywhere; sandboxed machines may hand
   each session a fresh /proc, so the script does this
   itself, every run), then probes the chroot with the
   image's own python3.
5. Runs the real installer (`install.py --defaults`) inside
   the chroot — the image's *own* arm64 Python and libraries
   do the work, translated by qemu. Assertion: the install
   log's "Installed for" line and the `INSTALLED` marker.
6. Points the installed config at a pretend upstream on the
   host (the same test surgery the x86 simulation uses),
   then runs the real `first-boot.sh` the same emulated way.
   Assertions read the markers in `first-boot.log`:
   first-boot started → the guardian answers → first-boot
   done, plus the done-marker file, the self-check's
   "I am live." sentence, and the review card's arrival in
   the boot folder (`boot/firmware/`, where a trixie Pi
   mounts its boot partition).

Why binfmt + chroot, stated plainly: two plainer approaches
were tried and measured on this qemu build. A bare chroot
without binfmt translates only the first binary; every child
exec of an arm64 program dies with "Exec format error". And
qemu's `-L` sysroot mode translates `openat` paths but not
`chdir` or `statx`, so the scripts' own `cd /opt/home-dome`
fails. With the binfmt handler registered, the kernel routes
every arm64 binary through qemu and the flow runs unmodified.

## What it does — Tier B (machine boot, when available)

If `qemu-system-aarch64` is installed, the script also boots
the *stock* image under qemu-system's `virt` machine:
`-snapshot` (the image is never mutated), serial console
captured to `boot-serial.log`, a hard timeout
(`HOMEDOME_QEMU_BOOT_TIMEOUT`, default 240s), and a memory
gate so the boot cannot starve a shared machine. Assertions
look for the kernel's banner and systemd's start in the
serial log. The Home Dome payload is *not* in this image —
assembling the finished image needs loop devices — so Tier B
proves the stock kernel and userspace boot under emulation;
Tier A proves what first boot does once running.

**Tier B has not been run on the machine that built this:**
`qemu-system-aarch64` is not installed there and its package
manager is locked, so the tier reports itself "not attempted"
and the summary prints that. The tier is scripted, bounded,
and ready for a machine that has the binary.

## The level reached — measured, not hoped

On 2026-12-26, on the build VM (1.5 shared CPUs), Tier A ran
end to end and **passed every assertion** in about 96
seconds: checksum, snapshot, payload, binfmt, probe,
emulated install, pretend upstream, emulated first boot, all
markers, the guardian's own spoken summary, the review card
in the boot folder.

**Exercised:** the payload's placement in the real image's
filesystem; the image's own arm64 userspace (Python,
libraries, shell) running the install and the whole
first-boot flow; the guardian answering, blocking and
reporting under emulation.

**Not exercised:** the ARM kernel booting (Tier B, above);
systemd as PID 1 (first-boot runs in its simulation mode,
starting services directly — the unit file itself is
asserted present and enabled by the main self-test); Pi
firmware and hardware; performance or timing (emulation
proves nothing about speed on a real Pi).

The rungs still owed, in order: a loop-capable build machine
assembling the finished image, a `qemu-system-aarch64`
machine boot of it, and the two-week soak on real Pi
hardware that the release gate already requires. This test
does not shorten that gate; it makes sure what arrives at
the gate has already run end to end once.

## Run it

```
sudo ./run-qemu-test.sh            # work files in ./.work-qemu
sudo ./run-qemu-test.sh /some/dir  # or name the work dir
```

Budgets (seconds, all overridable by environment):
`HOMEDOME_QEMU_PAYLOAD_TIMEOUT` 180, `HOMEDOME_QEMU_COPY_TIMEOUT`
300, `HOMEDOME_QEMU_INSTALL_TIMEOUT` 300,
`HOMEDOME_QEMU_FIRSTBOOT_TIMEOUT` 420,
`HOMEDOME_QEMU_BOOT_TIMEOUT` 240 (Tier B),
`HOMEDOME_QEMU_MIN_MEM_MB` 768 (Tier B memory gate).

Needs root, `qemu-user-static` (for `qemu-aarch64-static`),
`e2fsprogs` (for `debugfs`), `xz`, `curl`, and ~8 GB free.
First run downloads ~530 MB and extracts ~3 GB; the
extracted rootfs is cached in the work dir for later runs.
