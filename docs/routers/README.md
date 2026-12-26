# Pointing your router at the guardian

The guardian can only answer questions it is asked. This step —
telling your router *"when a device asks where something is, send
the question to the guardian"* — is the one job no installer can
do for you, because every router family hides the setting in a
different place. Find yours below. Each guide is written for a
non-technical reader and takes about five minutes.

**What you need before you start**

- The guardian machine's address on your network (something like
  `192.168.1.50`). Your router's device list shows it; the
  guardian's weekly report names it too. Give it a fixed address
  first if your router offers "DHCP reservation" — DEPLOY.md §3
  explains, and it matters: if the guardian's address changes,
  the house is pointing at an empty chair.
- Your router's admin password. It is often on a sticker on the
  router itself, unless someone changed it.
- Five unhurried minutes. Devices pick up the new setting as
  they rejoin or renew, over the next hours; restarting a device
  (or toggling its Wi-Fi) hurries it.

**One warning that applies to every guide below.** Many routers
have *two* DNS fields: one for the router itself (labelled
Internet, WAN, or just DNS) and one for what it hands to your
devices (labelled DHCP). The one that matters for Home Dome is
the **DHCP** one — that is the address your phones, TVs and
tablets are told to ask. Where a family only offers the router's
own field, the guide says so and says what that means. Menu names
also move between models and firmware versions; where a step
varies, the guide says so rather than pretending. If your screen
doesn't match, look for the same *words* — DNS, DHCP, LAN — in
nearby menus.

**Afterwards, prove it.** On the guardian machine:

```
python3 selfcheck.py
```

If the report starts arriving with your devices in it, the whole
house is asking the guardian. If the report says every question
came from one device (the router), your router is *relaying* DNS
itself — see the note in the ISP gateway guide and DEPLOY.md §5.

## The guides

- [Your router isn't listed / a plain router with a settings page](generic.md)
- [Netgear (Nighthawk and Orbi)](netgear.md)
- [TP-Link (Archer and Deco)](tp-link.md)
- [ASUS (ASUSWRT)](asus.md)
- [Linksys (Smart Wi-Fi and Velop)](linksys.md)
- [eero](eero.md)
- [Google Nest Wifi / Google Wifi](google-nest.md)
- [ISP gateways — Xfinity, AT&T, Spectrum and friends](isp-gateways.md)
  — including the honest list of gateways that will not let you
  change DNS at all, and the three ways around them, with what
  each one costs.
