# ISP gateways — the box your internet company gave you

The honest headline first: **many ISP gateways will not let you
change the DNS they hand out. At all.** This is not you failing
to find the setting; on these boxes the setting does not exist.

Known locked-down families, as of writing:

- **Xfinity xFi gateways (XB6, XB7, XB8).** No DNS field in the
  admin page (`10.0.0.1`) or the Xfinity app. Worse: with xFi
  **Advanced Security** switched on, the gateway *redirects*
  plain DNS questions from devices to Comcast's own resolvers,
  whatever the devices were told to ask.
- **AT&T fibre gateways (BGW210, BGW320, older Pace/NVG).** The
  gateway hands out its own address as DNS and offers no field
  to change what it hands out or where it forwards.
- **Spectrum, Sky, BT, Virgin and friends.** A mixed shelf —
  some models allow it (look under LAN/DHCP with the generic
  guide), several hide or ignore it. If the field isn't there
  after a honest hunt through the LAN and DHCP pages, yours is
  locked.

What it costs you, plainly: with a locked gateway and no
workaround, there is **no whole-home setting to change**. The
guardian can still protect devices one at a time (workaround 3),
but devices you don't set — a guest's phone, a new gadget —
won't be covered, and new-device alerts can't see them either.

## Workaround 1: your own router behind the gateway (the real fix)

Put the gateway into modem-only mode and let a router you own
do the house's DHCP and DNS:

- **Xfinity:** admin page → **Gateway → At a Glance → Bridge
  Mode: Enable**. The gateway's Wi-Fi switches off; plug your
  router into it. (xFi Pods and the app's device controls stop
  working in bridge mode.)
- **AT&T:** admin page (`192.168.1.254`) → **Firewall → IP
  Passthrough** → Allocation Mode **Passthrough**, Passthrough
  Mode **DHCPS-fixed**, and pick your router. Turn the
  gateway's own Wi-Fi off.
- **Others:** look for **Bridge Mode**, **Modem Mode** or
  **IP Passthrough** in the gateway's settings, or ask the ISP
  to enable it — some will, some won't.

Then follow your own router's guide in this folder.
**Costs:** buying a router if you don't have one; the ISP's
mesh pods and app features tied to the gateway stop working;
and you now own the router's updates. This is the only
workaround that gives the whole home — every device, named —
to the guardian.

## Workaround 2: switch off the ISP's filtering feature

If your only problem is redirection (Xfinity Advanced Security,
AT&T ActiveArmor and their cousins), turning the feature off in
the ISP's app usually lets per-device DNS be honoured again —
but on a locked gateway there is still no whole-home field, so
this only helps *combined* with workaround 3. **Cost:** the
ISP's filtering goes away — which the guardian replaces, on the
devices you set.

## Workaround 3: set the guardian on each device

Every phone, computer, console and TV can be told its own DNS
server in its network settings:

- **Windows:** Settings → Network & internet → your connection →
  Hardware properties → DNS server assignment → Edit → Manual →
  the guardian's address.
- **Mac:** System Settings → Network → your connection →
  Details → DNS → add the guardian's address at the top.
- **iPhone/iPad:** Settings → Wi-Fi → your network's (i) →
  Configure DNS → Manual → the guardian's address.
- **Android:** Settings → Network & internet → Private DNS is
  *encrypted* DNS to a public name — not this. For the
  guardian, edit the saved Wi-Fi network → Advanced → IP
  settings: Static, and set DNS 1 to the guardian (this also
  fixes the device's address, which the guardian likes).
- **TVs and consoles:** a DNS field usually hides in their
  network settings under "manual" or "custom".

**Costs, honestly:** every device is a small job; a device you
forget is unprotected; guests are unprotected; and a device
with a hand-set address of its own can confuse the guardian's
naming if two devices ever share one. It works, and for a
locked-gateway house with a handful of devices it may be
enough — but it is a compromise, and this guide won't call it
anything else.

## How you know it worked

Whichever workaround you took, the proof lives on the guardian
machine — run the self-check:

```
python3 selfcheck.py
```

(In Docker: `docker compose exec home-dome python3 selfcheck.py`.)
It opens in plain words — *I am live. I can see N devices.*
After workaround 1, N should grow toward the whole house, with
names. After workaround 3, only the devices you set by hand
will ever appear — each one that shows up in the weekly report
is one the guardian is genuinely guarding, and the ones that
don't appear are exactly the gap the costs section described.
