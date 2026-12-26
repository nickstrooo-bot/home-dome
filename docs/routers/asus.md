# ASUS — ASUSWRT routers (RT, ZenWiFi, ExpertWiFi)

ASUS is one of the friendlier families for this job: its DHCP
page has a real DNS field, so devices can be told to ask the
guardian directly.

## The steps

1. In a browser, go to `router.asus.com` (or `www.asusrouter.com`,
   or the router's address — often `192.168.1.1`, sometimes
   `192.168.50.1`; the sticker says) and sign in.
2. In the left menu, under **Advanced Settings**, click **LAN**.
3. Open the **DHCP Server** tab.
4. Find the **DNS Server** field (in the "DNS and WINS server
   setting" section on newer firmware). Type the guardian
   machine's address.
5. On firmware 3.0.0.4.388.22525 and newer there is a toggle
   labelled **Advertise router's IP in addition to user-specified
   DNS**. Turn it **off** — otherwise the router adds itself as a
   second DNS server and devices will ask it some of the time,
   unfiltered and unrecorded. (Trade-off, stated by ASUS itself:
   with it off, `www.asusrouter.com` stops reaching the settings
   page; use the router's number address instead.)
6. Leave the WINS field alone. Click **Apply**.
7. Devices pick the guardian up as they renew; toggling a
   device's Wi-Fi hurries it.

## How you know it worked

On the guardian machine, run the self-check:

```
python3 selfcheck.py
```

(In Docker: `docker compose exec home-dome python3 selfcheck.py`.)
It opens in plain words — *I am live. I can see N devices* —
and devices should appear by name in the weekly report as they
renew. If some devices never appear and their pages still load
unfiltered, the router's own address is still being handed out
alongside yours — that is step 5's toggle, still on.

## The other DNS page, so it doesn't confuse you

**WAN → Internet Connection** has its own **WAN DNS Setting**
(the router's own resolver; on the newest firmware it hides
behind an **Assign → Manual Setting** button). You do not need
it for Home Dome once the LAN field above is set — the LAN field
wins for devices. Newer ASUSWRT also offers a "DNS Privacy
Protocol" (DNS over TLS) on that WAN page; that is about the
*router's* questions, and the guardian already makes its own
encrypted-upstream choice, so leave it off to keep one story.
