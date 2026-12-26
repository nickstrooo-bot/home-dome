# Netgear — Nighthawk and Orbi

Netgear's settings live in the web page, not the phone app: the
Nighthawk and Orbi apps do not offer DNS settings. Use a browser
on a device connected to the router.

First, a Netgear quirk to know before it confuses you: on most
Netgear models, devices are always told to ask *the router*, and
the router forwards their questions to the servers you choose.
That is fine for Home Dome **if** the router passes each device's
questions on to the guardian — but a forwarding router can hide
which device asked (the router-relay problem, DEPLOY.md §5). The
Orbi in particular cannot hand devices a different DNS address
and cannot turn its forwarding off; what you set below is where
the Orbi itself asks. Newer Nighthawk models do have the LAN-side
field — step 6 — and it is the better setting when it exists.

## Nighthawk (most models)

1. In a browser, go to `routerlogin.net` (or `192.168.1.1`) and
   sign in with the admin password.
2. Click the **ADVANCED** tab at the top. (On the newest
   firmware, a dark sidebar: click **Settings**, then
   **Internet** — the fields below are the same.)
3. In the left menu: **Setup → Internet Setup**.
4. Scroll to **Domain Name Server (DNS) Address**.
5. Choose **Use These DNS Servers** and type the guardian
   machine's address as the **Primary DNS**. Leave Secondary
   empty unless you chose the soft fallback at install (see the
   index page). Click **Apply**.
6. *If your model offers it:* **ADVANCED → Advanced Setup → LAN
   Setup** has its own DNS fields on some models — set those to
   the guardian's address too; that is the address handed to
   devices directly, and it is the better of the two.
7. IPv6 has a separate page (**ADVANCED → Advanced Setup →
   IPv6**) with its own DNS field on many models. If your
   household uses IPv6, set it to the guardian as well, or
   devices may ask elsewhere over IPv6.

## Orbi

1. In a browser, go to `orbilogin.com` (or `routerlogin.net`,
   or `192.168.1.1`) and sign in.
2. Click the **ADVANCED** tab.
3. **Setup → Internet Setup**.
4. Under **Domain Name Server (DNS) Address**, choose **Use
   These DNS Servers**, type the guardian's address as Primary,
   and click **Apply**.
5. Know what you have: devices will still show the Orbi's own
   address as their DNS server — that is the Orbi forwarding,
   working as designed. The guardian will see questions arriving
   from the Orbi's address rather than from each device, so the
   weekly report may speak of one loud device instead of many.
   That is a limit of the Orbi, not a fault in your setup; the
   filtering itself works. Per-device names are what is lost.
6. If the DNS field is greyed out: Netgear Armor or Smart
   Parental Controls have taken over DNS. Turn them off first
   (you are replacing them), and the field frees up.

## How you know it worked

On the guardian machine, run the self-check:

```
python3 selfcheck.py
```

(In Docker: `docker compose exec home-dome python3 selfcheck.py`.)
It opens in plain words — *I am live* — and the weekly report
starts filling. On an Orbi, expect the report to name the Orbi
itself rather than each device: that is the forwarding described
above, working as designed, not a failed setup. On a Nighthawk
where you could set the LAN-side field (step 6), devices should
appear by name as they renew — toggling a device's Wi-Fi hurries
it.
