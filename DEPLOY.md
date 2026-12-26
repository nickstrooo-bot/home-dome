# DEPLOY.md — putting a dome over a house

Slow, complete instructions. Nothing here needs the internet except
the machine's normal DNS upstream, and nothing here phones home —
before, during, or after install.

## 0. What you need

- A machine that stays on. **The hardware ladder — same guardian
  at every rung:**
  - **A Raspberry Pi, if you have one.** The SD-card image
    (image/README.md) is the ten-minute path: flash it, plug the
    Pi into the router, read the review card it leaves you.
  - **A spare laptop, desktop or mini-PC, if you don't.** The
    installer path in §1, on Debian or Ubuntu. A laptop that
    sleeps is a guardian that sleeps — set it to never sleep.
  - **Docker, on a machine that already runs it.** One command
    (docker/README.md): `docker compose up -d`. A Linux host is
    the natural home for this rung — Docker Desktop on a Mac or
    Windows hides the container inside a virtual machine, off
    your home network; docker/README.md says so plainly and
    names the doors that work there instead.
  - **A virtual machine, on an always-on computer.** Free
    VirtualBox or UTM; the one requirement is *bridged*
    networking, explained in §1.
  Every rung runs the same code, writes the same review card,
  speaks the same weekly report, and answers the same
  self-check. Pick the rung you already own.
- Python 3.10 or newer (the Pi image and the Docker image carry
  their own; a spare computer needs it, and Debian/Ubuntu have
  it). Nothing else — the guardian is standard library only, so
  there is nothing to download and nothing to install from
  anywhere.
- Access to your router's settings page, and twenty unhurried
  minutes (ten, on the image path).

## 1. Install

Copy this folder to the machine (a USB stick is fine), then:

```
cd home-dome
python3 install.py --defaults
```

That is the default path: the guardian installs with the
standard choices pre-chosen — Quad9 over an encrypted
connection as the upstream, the family profile, SafeSearch
available on children's devices, scheduled list updates off,
loud failure — and writes a one-page **review card**
(`REVIEW-CARD.txt`, also printed on screen) saying what was
chosen for this house, in plain words, with the one line that
changes each choice. Read the card; changing your mind about
any line on it is one command, not a reinstall.

If you would rather be asked, run `python3 install.py` with no
flag and it asks seven questions, each explained before you
answer it: the
household's name for reports; where alerts go (press enter for a
file on the machine); the protection profile (`family` is the
sensible default); **who answers the questions the guardian allows
through** — the upstream resolver — with the choice between an
encrypted road (DNS over TLS) and a plain one stated in words,
including who will see the names either way; whether children's
devices get SafeSearch forcing; whether the blocklists may fetch
their own scheduled updates (off unless you say yes — the fetch is
a plain download of public files and carries nothing about your
household, and §6 covers the by-hand alternative); and what
happens to the house's internet if this machine dies (§5 — the
installer will not let you skip the thinking).

It writes `config.json` and a `data/` folder, backs up any
previous config as `config.json.bak`, runs preflight checks in
plain language — port 53 free or not, IPv6 present or not, and the
router-relay warning (*some routers answer DNS themselves and hand
the guardian one address for the whole house, which hides your
devices from it; if yours does, the fix is the router's "DNS
relay" or "DNS proxy" setting, off*) — and generates the systemd
units into `deploy/generated/`, including the weekly report timer
and, if you chose scheduled updates, the list timer.

Before going further, prove the copy is sound:

```
python3 selftest.py
```

You want the last line to say all checks passed. The
suite simulates two weeks in a fictional household and includes
the no-phone-home proof: a socket guard fails the run if any code
reaches for the internet during the weeks, and a separate check
proves the list-update fetch carries nothing about the household.

### The same install, other doors

**Docker.** On a Linux machine that runs Docker:
`cd docker && docker compose up -d`. The container's first
start runs this same `install.py --defaults` — same config, same
review card (it is printed in the container log) — and the
guardian, watchdog and weekly report loop run as one container
on the host's network. The household's diary and config live in
a named volume on that machine. Full notes: docker/README.md.

**A virtual machine.** Create a small Debian or Ubuntu VM
(1 GB of memory is plenty) in VirtualBox, UTM, or your
hypervisor of choice, and set its network adapter to **bridged**
mode — this is the one requirement that decides whether the
route works at all. Bridged, the VM is a citizen of your home
network with its own address, and devices can ask it questions
by name. Behind NAT (the default in some tools), the VM hides
behind the host's address: the router cannot point the house at
it, and every question would arrive wearing the host's name.
Then install exactly as above, inside the VM. The honest cost
of this rung: the guardian is awake only while the host is, and
a host that sleeps or reboots takes the house's DNS with it —
the loud-failure choice from §5 applies.

**A spare computer, two field notes.** (1) Power: set the
machine to never sleep (and, on a laptop, to do nothing when
the lid closes, if it will live closed). (2) Ubuntu desktops
run a stub resolver on 127.0.0.53:53; if the preflight says
port 53 is taken, the usual fix is `DNSStubListener=no` in
`/etc/systemd/resolved.conf` and a restart of
systemd-resolved — or run the guardian on the machine that
isn't doing that.

## 2. Name your devices

Open `config.json`, find `devices.known`, and list the household's
devices by the fixed address each one holds (next step makes the
addresses fixed). Give each a plain name — the weekly report speaks
these names aloud — and set `"kid": true` on the children's devices.
Under the family profile, kid devices also get social and gambling
sites blocked; adult devices never do. If you chose SafeSearch
forcing at install, it applies to the kid devices only: their
searches are signposted to the search engines' own safe versions.
It flips those services' own switches — it cannot see inside a
search, and a browser doing its own encrypted DNS walks around it,
as it walks around any DNS guardian.

## 3. Give devices fixed addresses

In your router's settings (usually under *LAN* or *DHCP*), reserve
an address for each device you named, using its MAC address — every
router calls this "DHCP reservation" or "static lease", and every
device's MAC is printed in its own settings. The guardian knows
devices by their address; a device whose address changes will be
greeted as a stranger, with an alert. Safe, but noisy.

## 4. Start the guardian and the watchdog

By hand, to see it work:

```
python3 guardian.py &
python3 watchdog.py &
python3 report.py        # a report from whatever has been logged so far
```

For keeps, use systemd. The installer already generated units
fitted to this machine in `deploy/generated/`; activating them is
one deliberate step, run as root:

```
sudo python3 install.py --systemd
```

That copies the generated units into `/etc/systemd/system/`,
reloads systemd, and enables the guardian, the watchdog, and the
weekly report timer (plus the list timer, if you chose scheduled
updates). Or do it by hand with the static units in `deploy/`:

```
sudo useradd --system --home /opt/home-dome homedome
sudo cp -r . /opt/home-dome
sudo chown -R homedome:homedome /opt/home-dome
sudo cp deploy/home-dome.service deploy/home-dome-watchdog.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now home-dome home-dome-watchdog
```

The units grant only the one capability an unprivileged process
needs to bind port 53 (`CAP_NET_BIND_SERVICE`) and let the service
write only to its own `data/` directory.

**Port note.** If something else already owns port 53 on the machine
(some systems run a stub resolver), either disable that stub or set
`"port": 5353` in `config.json` and point the router at 5353 if it
allows a port; most routers do not. The honest fix is the stub's
off switch — on Raspberry Pi OS there usually isn't one running.

## 5. Point the house at the guardian

In the router's DHCP/LAN settings, set the **DNS server** it hands
out to the guardian machine's address. That is the whole cutover:
every device that joins or renews will start asking the guardian.
Devices pick it up as they come and go; restarting a device (or its
Wi-Fi) hurries it.

Every router family hides this setting in a different place, so
there is a plain-language, step-by-step guide per family —
generic routers, Netgear, TP-Link, ASUS, Linksys, eero, Google
Nest, and the ISP gateways, including the honest list of
gateways that will not let you change DNS at all and the three
ways around them: **docs/routers/** (start at
docs/routers/README.md).

**The failure choice, stated plainly.** You picked this at
install; here is what you picked. *Loud* (the default): if the
guardian machine dies and it is the only DNS server, the house
loses name resolution — loudly, and the watchdog's alert says why.
That loudness is a design decision: the alternative failure, a
filter that quietly stops filtering, is how households end up
believing they are protected when they are not. *Soft fallback*:
the router also lists a second, ordinary DNS server, and devices
that can't reach the guardian ask there instead — knowing that any
question a device chooses to send there is neither filtered nor
logged. There is no third option; anyone who sells you one is
describing the second option quietly. One honest limit either way:
the watchdog lives on the same machine as the guardian, so if the
machine itself dies — power, hardware — nothing survives to send
the alert. The choice above is about what the *house* experiences;
no software on a dead box can speak.

**A note on who answers.** The installer's default is Quad9 over
an encrypted connection. If you would rather no outside resolver
see the household's questions at all, the grown-up alternative is
a local recursive resolver (Unbound is the usual choice) running
on the same machine: point the guardian's upstream at 127.0.0.1
and let Unbound walk the DNS tree itself, validating DNSSEC
properly on the way — something the guardian, standard library
only, honestly cannot do (it asks its upstream to validate and
passes the answer bit through). The trade: slower first answers,
and the root and TLD servers see your questions instead of one
resolver seeing all of them. The weekly report names whichever
upstream is configured, so the choice stays visible.

## 6. The weekly rhythm

- Alerts land in `data/alerts.txt` (and your webhook, if you set
  one) the moment they happen: new devices, guardian down,
  guardian recovered, a refused blocklist set, a disk running low.
- Once a week, the report timer (generated at install) runs
  `python3 report.py`, which writes `data/weekly-report.txt` and
  prints it. Read it aloud to whoever shares the house; it was
  written for exactly that. Running it by hand works any time. If
  you didn't use the systemd units, the cron line does the same
  job:

```
0 19 * * 0  cd /opt/home-dome && /usr/bin/python3 report.py
```

(Sunday, 7 p.m. Adjust to your household's habits.)

- **The lists look after themselves, within the rails.** The
  guardian prunes its own log automatically — detail older than
  eight weeks is folded into weekly counts and deleted — and the
  watchdog warns before the disk can fill. For the blocklists:

```
python3 lists.py status     # what set is running, how big, whose it is
python3 lists.py update     # fetch a fresh set (only if you allow it)
python3 lists.py import /media/usb/bundle   # the by-hand path: a
                            # folder of category files from a stick
python3 lists.py rollback   # go back to the previous set
```

  An update is installed only if it passes integrity checks and
  sanity floors — a set that shrank suspiciously, or a download
  that isn't a list at all, is refused and the running set is left
  untouched. The previous set is always kept, so rollback is one
  command and costs nothing. If you chose scheduled updates at
  install, the list timer runs `update` weekly; if you didn't,
  nothing ever fetches, and `import` from a bundle you downloaded
  elsewhere is the way lists stay fresh.

## 7. If it breaks

- **No internet anywhere.** Check the guardian machine is on and
  `systemctl status home-dome` says running. Restart it:
  `sudo systemctl restart home-dome`. If the machine itself is
  dead, point the router's DNS back to its old setting and the
  house is online again; the dome can be rebuilt at leisure.
  Nothing about a dead dome endangers the house beyond the outage
  itself — and the watchdog will have said so, in the alert file,
  with a timestamp.
- **A device is greeted as a stranger every day.** Its address is
  changing. Reserve it in the router (§3), and check the device
  hasn't turned on "private/randomised MAC address" for your home
  network — if it has, turn that off for home; that feature is for
  cafés, and it defeats any naming, ours or anyone's.
- **Something is blocked that shouldn't be.** Find the name in
  `data/` (the report and alerts name it; the database knows the
  category), then remove or comment the line in the matching
  `blocklists/` file and restart the guardian. Your lists, your
  call — that is the design, not a workaround. For a name blocked
  by the bundled snapshot rather than your own files, the answer
  is the allowlist: add the name to `blocklists/allowlist.txt`
  and it beats every list, bundled included.
- **A "list problem" alert arrived.** A bundled set failed its
  integrity check and was refused whole; until a good set is
  installed, the guardian is running on the household's own lists
  alone — protection is thinner, not gone. Run
  `python3 lists.py status` to see what the guardian is actually
  running on, then `python3 lists.py rollback` to restore the
  previous set if one exists, or `update` / `import` a fresh set
  when convenient.
- **A "disk low" alert arrived.** The diary is not the problem it
  was in phase 1 — retention folds and deletes old detail on its
  own — so a low disk means the machine is full of something else.
  Free space; if it ever does fill, the guardian cannot write its
  log and will stop, which is why the watchdog speaks up first.

## 8. Uninstall

```
python3 install.py --uninstall
```

Then point the router's DNS back to what it was, and delete the
folder if you like. No account to close, nothing to cancel, nothing
left behind anywhere else — there was never anywhere else.
