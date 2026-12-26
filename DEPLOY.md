# DEPLOY.md — putting a dome over a house

Slow, complete instructions. Nothing here needs the internet except
the machine's normal DNS upstream, and nothing here phones home —
before, during, or after install.

## 0. What you need

- A machine that stays on: a Raspberry Pi (any model that runs a
  current Raspberry Pi OS; a Pi 3 or later is comfortable), or a
  spare laptop/desktop, on the home network, ideally wired to the
  router with a cable.
- Python 3.10 or newer. Nothing else — the guardian is standard
  library only, so there is nothing to download and nothing to
  install from anywhere.
- Access to your router's settings page, and twenty unhurried
  minutes.

## 1. Install

Copy this folder to the machine (a USB stick is fine), then:

```
cd home-dome
python3 install.py
```

Three questions: the household's name for reports, where alerts go
(press enter for a file on the machine), and the protection profile
(`family` is the sensible default). It writes `config.json` and a
`data/` folder, and backs up any previous config as
`config.json.bak`.

Before going further, prove the copy is sound:

```
python3 selftest.py
```

You want the last line to say all checks passed. The suite simulates
a week in a fictional household and includes the no-phone-home
proof: a socket guard fails the run if any code reaches for the
internet during the week.

## 2. Name your devices

Open `config.json`, find `devices.known`, and list the household's
devices by the fixed address each one holds (next step makes the
addresses fixed). Give each a plain name — the weekly report speaks
these names aloud — and set `"kid": true` on the children's devices.
Under the family profile, kid devices also get social and gambling
sites blocked; adult devices never do.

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

For keeps, use the systemd units in `deploy/`:

```
sudo useradd --system --home /opt/home-dome homedome
sudo cp -r . /opt/home-dome
sudo chown -R homedome:homedome /opt/home-dome
sudo cp deploy/home-dome.service deploy/home-dome-watchdog.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now home-dome home-dome-watchdog
```

The unit grants only the one capability an unprivileged process
needs to bind port 53 (`CAP_NET_BIND_SERVICE`) and lets the service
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

**The failure choice, stated plainly.** If the guardian machine dies
and it is the only DNS server, the house loses name resolution —
loudly, and the watchdog's alert says why. That loudness is a
design decision: the alternative failure, a filter that quietly
stops filtering, is how households end up believing they are
protected when they are not. If you prefer soft failure, add your
old DNS (or your provider's) as the router's *second* DNS server —
knowing that any question a device chooses to send there is neither
filtered nor logged. There is no third option; anyone who sells you
one is describing the second option quietly.

## 6. The weekly rhythm

- Alerts land in `data/alerts.txt` (and your webhook, if you set
  one) the moment they happen: new devices, guardian down,
  guardian recovered.
- Once a week, run `python3 report.py`. It writes
  `data/weekly-report.txt` and prints it. Read it aloud to whoever
  shares the house; it was written for exactly that. On a Pi, a cron
  line does it for you:

```
0 19 * * 0  cd /opt/home-dome && /usr/bin/python3 report.py
```

(Sunday, 7 p.m. Adjust to your household's habits.)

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
  call — that is the design, not a workaround.

## 8. Uninstall

```
python3 install.py --uninstall
```

Then point the router's DNS back to what it was, and delete the
folder if you like. No account to close, nothing to cancel, nothing
left behind anywhere else — there was never anywhere else.
