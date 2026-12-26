# Google Nest Wifi and Google Wifi

Google's routers are run entirely from the Google Home app, and
they do offer custom DNS — as the router's own resolver, which
the Google router then serves to your devices by forwarding.

## The steps

1. Open the **Google Home app** and choose your home.
2. Tap **Wifi**.
3. Tap the **Settings** gear (top right).
4. Tap **Advanced networking**.
5. Tap **DNS**.
6. Choose **Custom** and enter the guardian machine's address
   as the primary server. Leave the secondary empty unless you
   chose the soft fallback at install.
7. Tap **Save**. The network restarts to apply it.

App layouts shift between versions; if the gear isn't where
step 3 says, the path is still Wifi → Settings → Advanced
networking → DNS in every version we know of — hunt those words
in that order.

## What to expect

Like the eero and the Orbi, the Google router forwards: devices
ask the router, the router asks the guardian. Filtering works
in full. The weekly report may see the router's address on most
questions rather than each device's, which costs the report its
device-by-device names — a limit of the forwarding design, not
of your setup. There is no DHCP-side DNS field on Google's
routers to do it the direct way.

## How you know it worked

On the guardian machine, run the self-check:

```
python3 selfcheck.py
```

(In Docker: `docker compose exec home-dome python3 selfcheck.py`.)
It opens in plain words — *I am live* — and blocked things
start appearing in the weekly report, mostly under the
router's name (the forwarding above). If nothing arrives at
all, the Custom choice didn't save — reopen the DNS page and
check it still says Custom with the guardian's address.
