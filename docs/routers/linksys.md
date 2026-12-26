# Linksys — Smart Wi-Fi routers and Velop mesh

Linksys ships two interfaces. The browser page (Smart Wi-Fi,
on EA-series routers and available on Velop) has the field you
want. Velop mesh systems are usually run from the Linksys app,
which changes the *router's* DNS rather than the DHCP handout —
the distinction matters, and this guide is honest about it.

## Smart Wi-Fi (browser) — the DHCP field

1. In a browser, go to `myrouter.local` (or `linksyssmartwifi.com`,
   or `192.168.1.1`) and sign in with the router password.
2. Open **Router Settings → Connectivity**.
3. Open the **Local Network** tab.
4. In the DHCP Server section, set **Static DNS 1** to the
   guardian machine's address. Leave Static DNS 2 and 3 empty
   unless you chose the soft fallback at install.
5. Click **Save** (newer firmware) or **Apply**, and restart the
   router if it asks.
6. On classic firmware (older EA models, no Connectivity page):
   the same fields live at **Setup → Basic Setup**, under the
   DHCP section, also called Static DNS 1–3.

## Velop (Linksys app)

1. Open the **Linksys app** and sign in.
2. Tap the menu (top left) → **Advanced Settings → Local
   Network Settings**.
3. Scroll to **DNS Settings**, choose **Manual**, enter the
   guardian's address, and **Save**. (On some versions: gear
   icon → **Advanced Settings → Internet Settings → IPv4 → DNS
   Provider: Manual** — the wording moved between app versions;
   the Manual DNS fields are what you're hunting.)
4. Know what you have: on Velop, devices are told to ask the
   parent node, which forwards to the DNS you set — so, like
   the Orbi, the guardian may see questions arriving from the
   node rather than from each device. Filtering works;
   per-device names in the report may not. If your Velop offers
   the browser's **Connectivity → Local Network** page (step
   1–5 above, via local admin), that path names devices
   properly and is the better one.
5. Note: choosing Manual DNS turns off Linksys Safe Browsing,
   because only one set of DNS servers can be in charge. You
   are replacing it; that is expected.

## How you know it worked

On the guardian machine, run the self-check:

```
python3 selfcheck.py
```

(In Docker: `docker compose exec home-dome python3 selfcheck.py`.)
It opens in plain words — *I am live* — and the weekly report
starts filling. If you used the browser's Connectivity page,
devices should appear by name as they renew. If you used the
app's Manual DNS, expect the report to name the Velop node
rather than each device — the forwarding described in step 4,
working as designed, not a failed setup.
