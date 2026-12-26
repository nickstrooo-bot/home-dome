# Home Dome in Docker

For any machine that already runs Docker and stays on — a home
server, a NAS that runs containers, a mini-PC. One command, the
same guardian, the same report, the same self-check sentence as
every other door.

## The whole deploy

From this folder:

```
docker compose up -d
```

That is all. The first start installs the guardian with the
standard choices — literally the same `install.py --defaults`
the Pi image's first boot runs — and prints the review card into
the container log. Then the guardian, its watchdog and the
weekly report loop run as one container.

## The everyday commands

```
docker compose logs -f            # watch it work (first start prints the review card)
docker compose exec home-dome cat REVIEW-CARD.txt
docker compose exec home-dome python3 selfcheck.py
docker compose restart            # restart the appliance
docker compose down               # stop it (the diary stays)
docker compose down -v            # stop it and DELETE the household diary — your call, never automatic
```

## Things worth knowing before you start

- **Host networking is deliberate.** The compose file sets
  `network_mode: host`: the guardian must hear DNS questions
  from your devices' real addresses and answer on port 53 at an
  address your router can point to. A bridge network would hide
  every device behind one address and cost the report its
  device names. The cost of host networking: the container
  shares the host's network, so **port 53 on the host must be
  free**. Ubuntu desktops run a stub resolver on 127.0.0.53 —
  the installer's preflight will say if the port is taken; the
  usual fix is one line (`DNSStubListener=no`) in
  `/etc/systemd/resolved.conf` and a restart of
  systemd-resolved, or run the guardian on a machine that isn't
  doing that.
- **Where things live.** The diary (database, alerts, weekly
  reports) and the household's config live in the named volume
  `home-dome-data`, on this machine. Nothing is sent anywhere;
  the guardian's only outbound calls are the ones the review
  card names.
- **Your settings.** They live in `data/config.json` inside the
  volume (the container's `config.json` is a link to it), so
  they survive container recreates and image updates. Edit with
  `docker compose exec home-dome python3 install.py` for the
  asked-out-loud path, and the review card regenerates to match.
- **Updating.** `docker compose build && docker compose up -d`.
  The volume is untouched; the guardian picks up where it left
  off.
- **The router step is still yours** — point your router's DNS
  at the Docker host's address. Guides: ../docs/routers/.

## Docker Desktop on a Mac or Windows — read this first

Host networking is a **Linux** feature, and the compose file
depends on it. On a Linux Docker host, everything above works
as written. Docker Desktop on a Mac or Windows is a different
animal: your containers live inside a small Linux virtual
machine that Docker Desktop runs for you, so `network_mode:
host` shares *that VM's* network — not your computer's place
on the home network. Your router cannot point the house at
the container, and devices cannot reach it at your computer's
address. (Docker Desktop 4.29 and newer offers an opt-in
host-networking switch — Settings → Resources → Network →
*Enable host networking* — but even with it on, treat this
door as unproven for a house DNS server: run the self-check,
and if devices cannot reach the guardian at the host's
address, the door is closed on that machine.)

The reliable doors on a Mac or Windows computer are the **VM
route** in ../DEPLOY.md §1 — a small Linux virtual machine
with *bridged* networking, which is a true citizen of your
home network — or any Linux machine you already have.

**The bridge fallback, with its cost stated.** A second
compose file is shipped for hosts where host networking
genuinely cannot work:

```
docker compose -f docker-compose.yml -f docker-compose.bridge.yml up -d
```

It publishes port 53 instead of sharing the host network, so
the guardian *is* reachable at the host machine's address and
filtering works in full. The cost: every question arrives
wearing the Docker bridge's own address, so the weekly report
sees one device — the bridge — instead of your household.
Per-device names, per-device rules and new-device alerts are
what you give up. It is a working door, but it is the lesser
one, and it is labelled that way on purpose.
