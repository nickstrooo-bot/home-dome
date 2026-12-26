# eero (Amazon's mesh)

Good news first: eero *does* let you set custom DNS for the
whole home, from the app, and the setting itself needs **no
subscription** — it is a standard eero feature. The catch is
narrower and stranger: if you *pay* for eero Plus and its
filters are switched on, they take DNS over and the Custom
DNS page locks until the filters are off. It is the router's
own DNS (eero forwards for its devices), with the consequences
named in step 5.

## The steps

1. Open the **eero app** and choose your network.
2. Tap **Settings** (bottom right).
3. Tap **Advanced networking**.
4. Tap **DNS**.
5. Turn on **Custom DNS** and enter the guardian machine's
   address as the IPv4 nameserver. (Older app versions put this
   under the top-left menu → **Network settings → DNS**; the
   page itself is the same.)
6. Tap **Save** (top right). The eero network restarts to apply
   it — expect a minute or two without Wi-Fi.

## If the DNS page is greyed out

eero Plus filtering has taken DNS over. Turn it off first —
you are replacing it: **Home** tab → the box under **Security &
privacy** → **Network Controls** → turn off **Advanced
Security** and **Ad Blocking**, and remove any active Content
Filters and Block/Allow entries. Then come back to step 2.

## What to expect afterwards

- Devices will show the gateway eero's address as their DNS
  server. That is eero forwarding to the guardian — correct —
  and with eero's **Local DNS caching** on, doubly so. The
  filtering works either way.
- Because the questions arrive via the eero, the guardian may
  see one very busy "device" (the gateway) instead of your
  household device by device. Per-device names in the weekly
  report are the cost; nothing about the stopping is weakened.
- **Bridge mode:** if your eeros run in bridge mode behind
  another router, Custom DNS is unavailable on the eero — the
  router in front hands out DNS, so set it there instead
  (find that router's guide in this folder).

## How you know it worked

On the guardian machine, run the self-check:

```
python3 selfcheck.py
```

(In Docker: `docker compose exec home-dome python3 selfcheck.py`.)
It opens in plain words — *I am live* — and blocked things
start appearing in the weekly report. Expect the report to
name the gateway eero rather than each device (the forwarding
above); that is eero working as designed, not a failed setup.
If the report shows nothing at all arriving, the usual cause
is an eero Plus filter still on — revisit the greyed-out
section above.
