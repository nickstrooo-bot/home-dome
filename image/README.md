# The Home Dome SD-card image

The ten-minute path, as a card you flash. Download the finished
image, write it to a microSD card, put the card in a Raspberry
Pi, plug the Pi into your router with a cable — and the guardian
installs itself, starts itself, checks itself, and leaves its
review card where you can read it. The only job left after that
is pointing your router's DNS at the Pi (../docs/routers/).

Where to get it: a finished image, built and boot-tested by
the project's own pipeline, is linked from the
[Releases page](https://github.com/nickstrooo-bot/home-dome/releases)
of this repository — the release notes point to the pipeline
run that holds it. Building it yourself, from the official
stock image, is the rest of this file.

This folder builds that image. It is a build tool, not a
product: the image itself is assembled from the official
Raspberry Pi OS Lite image plus the payload in this project.

## What is verified, and what is not — read this first

Verified on an ordinary computer, by the project's self-test
(`python3 selftest.py`, the Phase 1.6 section):

- the payload assembles correctly (application tree, first-boot
  unit enabled, boot-partition letter, config scrubbed of the
  sample household);
- the first-boot script, run in a sandbox that mimics the Pi's
  filesystem, installs the guardian with the standard choices,
  starts it, proves it live with the self-check, leaves the
  review card on the boot partition, marks itself done, and
  does nothing on a second run;
- the stock Raspberry Pi OS image this build starts from was
  downloaded and its published SHA-256 checksum verified;
- the stock image's partition layout was read and matches what
  the build script expects (partition 1: FAT32 boot;
  partition 2: Linux root filesystem).

Verified by the emulation test (`image/qemu/run-qemu-test.sh`,
Tier A, run 2026-12-26 on the build machine — full account in
`image/qemu/README.md`):

- the payload, laid into the *real* stock image's own root
  filesystem, installs and boots its first boot end to end
  under qemu user-mode emulation: the image's own arm64
  Python runs the installer, the guardian answers, blocks and
  reports, the self-check speaks, and the review card lands
  in the boot folder — every step asserted on markers in the
  logs, every step under a hard timeout;
- the payload build itself was caught copying the qemu work
  directory into itself (a missing tar exclude; 84 GB of
  recursion before it was killed) — the exclude is fixed in
  `build-image.sh`, dynamically as well as by name, and the
  bounded test now proves the payload assembles in seconds.

Verified by the GitHub Actions image pipeline
(`image/actions/run-image-pipeline.sh`, Run #1, 2026-12-26):

- the finished image **assembles** on an ordinary Linux runner:
  the stock image downloaded and checksum-verified, the payload
  laid into its partitions with loop devices, the compressed
  artifact and its checksum produced;
- the same run's first boot attempt **failed at the first
  marker**: the stock Raspberry Pi kernel, booted directly on
  the emulator's generic `virt` machine, produced no serial
  output at all — Pi kernels are built for Pi hardware and
  commonly stay silent on the generic machine.

The pipeline's boot now uses a stand-in: a generic arm64
kernel (Debian's cloud flavour, built for virtual machines,
fetched and signature-checked against Debian's signed package
index) plus a small initramfs that loads the virtio disk
driver and hands over to the image's *real* root filesystem.
The stand-in kernel's matching modules are copied into the
boot copy only — never the artifact — so the booted system's
module loader works under it.

Run #2 (2026-12-26) booted that stand-in kernel — the kernel
spoke — but the guest exited inside twenty seconds and no
first-boot marker was ever written. The root cause was in the
initramfs, not the image: it shipped an empty `/dev`, so the
kernel could not open a console for the stand-in init, which
ran mute with its standard streams closed; the first failure
inside it dropped to a shell that died on the spot, and the
pipeline discarded the serial log that would have said so.
The initramfs now carries static console nodes and re-attaches
its streams, its failures end in a spoken FAILED and a
power-off, and the serial log's tail is part of every report.
That fix's run is the next thing owed; this section will be
updated with what it actually proves, and nothing more.

Runs #3–#5 (2026-12-26) then walked the boot the rest of the
way, each failure read out of the preserved logs rather than
guessed at. Run #3's log named the deeper fault the mute init
had hidden: the initramfs's "busybox" was its package's
initramfs-tools hook *text* file, picked by a bare
`find -name`, and the kernel refused `/init` with ENOEXEC —
"No working init found." The binary is now named by its exact
path and verified as an arm64 ELF before the initramfs is
built. Run #4 booted the whole system — first boot ran end to
end — and Run #5, with one dishonest marker anchored to the
exact line it claimed to measure, told the remaining truth:
the guardian was never started until *after* the first boot
had finished and its self-check had already asked. The cause
was in this project's own unit file: the first-boot unit
declared `Before=` the guardian and watchdog services, while
the first-boot script itself starts those services and then
waits for the guardian to answer — an ordering that makes the
proof step impossible under systemd, on any hardware. (The
sandbox first-boot simulation could not see it: it starts the
guardian directly, by design.) The `Before=` line is removed;
the script's own order — install first, then activate — is
the sequencing, as the script's header always described.

Run #6 (2026-12-26) is the proof: **ASSEMBLED AND BOOTED**,
all six markers found, in the pipeline's own words. The
guardian's self-check, run inside the booted image against
the guardian the boot itself had started, said: *"I am live.
I can see 0 devices. In the time I have been watching, I have
already stopped the device at 127.0.0.1 calling Google's
website tracker once. My watchdog is awake, and your weekly
report is scheduled."* (Zero devices is the emulator's truth:
the only caller was the guardian's own house on loopback.)

**Not verified: the finished image booting on a real Pi.**
The emulated boot of the finished image IS now verified —
GitHub Actions Run #6, above: assembled on a runner, booted
under qemu-system with a stand-in generic kernel against the
image's real root filesystem, first boot completed, the
guardian live and answering. What no emulator can prove is
the Pi's own kernel and firmware path, and what no single
boot can prove is time: do not treat this image as fully
proven until a Pi has booted it and the two-week soak has
run. The local emulation test's Tier B — a qemu-system
machine boot run on the build machine — remains scripted
and unrun here: `qemu-system-aarch64` is not installed on
the build machine and its package manager is locked; the
Actions pipeline is where the machine boot is exercised.

## Inputs

| Input | What | Where from |
| --- | --- | --- |
| Stock image | Raspberry Pi OS Lite, 64-bit, 2026-12-24 release (Debian trixie): `2026-12-24-raspios-trixie-arm64-lite.img.xz`, 555,581,064 bytes | downloads.raspberrypi.com — the script downloads it and checks it against the publisher's own `.sha256` file before touching it |
| The payload | This project's files, copied by the script with the sample household scrubbed out of the config | This folder's parent |
| A build machine | Linux with root, loop devices, and `curl`, `xz`, `sha256sum`, `openssl`, `python3`; about 6 GB free | Yours |
| Optional | `--pi-user NAME --pi-password PASS` to bake a login into the image (stored only as a salted hash in the boot partition, the way Raspberry Pi Imager does it) | You |

## Build

```
./build-image.sh                     # full build → image/dist/
./build-image.sh --payload-only DIR  # just the payload tree
```

Full build: download (resumable) → verify the publisher's
checksum → assemble the payload → open the image's two
partitions → lay the payload into `/opt/home-dome`, enable the
first-boot service, put READ-ME-FIRST.txt on the boot partition,
enable SSH → compress → write
`home-dome-raspios-lite-arm64.img.xz` and its `.sha256`.

If the build machine has no loop devices, the script stops
after the verified download and the payload assembly and tells
you exactly that, leaving both in `image/.work/` — nothing
half-written, nothing claimed.

## Flash it, and check what you flashed

1. **Verify the download first.** In the folder with the image:

   ```
   sha256sum -c home-dome-raspios-lite-arm64.img.xz.sha256
   ```

   It must answer `OK`. If it doesn't, the file is damaged or
   isn't ours — download it again; do not flash it.

2. Write it to a microSD card (8 GB or larger) with **Raspberry
   Pi Imager** (choose "Use custom image"), **balenaEtcher**, or
   `dd` if that's your tool. Imager may offer to apply its own
   settings (Wi-Fi, user, SSH) — those are fine and work with
   this image; the guardian does not depend on them.

3. Put the card in the Pi, connect the Pi to the router with a
   network cable, and power it on. (The image does not know your
   Wi-Fi password; a cable is the reliable first boot. Wi-Fi can
   be set up afterwards like any Pi.)

4. Give it a few minutes. Then take the card's boot partition —
   it shows up as a small drive named `bootfs` on any computer —
   and read **REVIEW-CARD.txt** and **FIRST-BOOT-CHECK.txt**,
   which the Pi leaves there. The check file opens with the
   guardian speaking for itself: *"I am live. I can see N
   devices…"*

5. Point your router's DNS at the Pi's address (the router's
   device list shows it). Guides for each router family:
   ../docs/routers/.

## What first boot does (all of it testable, all of it tested)

`home-dome-firstboot.service` runs `image/firstboot/first-boot.sh`
once — a guard file means never again:

1. `install.py --defaults` — the guardian installs itself with
   the standard choices (see ../REVIEW-CARD.txt for what those
   are, in plain words).
2. The services are enabled through the installer's own systemd
   path, and the guardian and watchdog start.
3. `selfcheck.py` runs; its spoken summary and PASS/FAIL lines
   are saved to the boot partition as FIRST-BOOT-CHECK.txt,
   next to a copy of the review card.
4. The first-boot service disables itself and writes its
   done-marker.

If anything in step 1 fails, no marker is written and the next
boot tries again — a half-installed guardian never pretends to
be finished.
