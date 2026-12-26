# TP-Link — Archer routers and Deco mesh

TP-Link has two worlds: **Archer** routers with a browser page,
and **Deco** mesh systems that live in the Deco phone app. Yours
is one or the other.

## Archer (browser page)

TP-Link also keeps two DNS fields, and here the DHCP one is easy
to reach — it is the one to change.

1. In a browser, go to `tplinkwifi.net` (or `192.168.0.1` — some
   models use `192.168.1.1`; the sticker says) and sign in.
2. Go to **Advanced → Network → DHCP Server**.
3. Set **Primary DNS** to the guardian machine's address. Leave
   **Secondary DNS** empty unless you chose the soft fallback at
   install. (If the fields show `0.0.0.0`, that is TP-Link's way
   of saying "hand out the router itself" — type the guardian's
   address over it.)
4. Click **Save**. TP-Link expects a router restart for new DNS
   settings on many models — if it offers one, take it, and
   expect a minute offline.
5. Devices receive the guardian's address as they renew. Toggle
   a device's Wi-Fi off and on to hurry it.
6. Older firmware (the green interface) puts the same fields at
   **DHCP → DHCP Settings**. Very old models hide them in the
   same place with fewer words around them.
7. The Tether phone app can change the *router's own* DNS on
   many models but generally not the DHCP field — use the
   browser page for this job.

Note the other field, so it doesn't undo you later:
**Advanced → Network → Internet** holds the DNS the *router
itself* uses. Leaving the DHCP field blank would make devices
ask the router, which forwards there. You set the DHCP field,
so devices ask the guardian directly — the router's own setting
can stay as it is.

## How you know it worked

On the guardian machine, run the self-check:

```
python3 selfcheck.py
```

(In Docker: `docker compose exec home-dome python3 selfcheck.py`.)
It opens in plain words — *I am live. I can see N devices* —
and because you set the DHCP field, devices should appear by
name as they renew. If the self-check sees only the router,
you changed the Internet field instead of the DHCP one; go
back to step 2.

## Deco (phone app)

Deco is set from the Deco app only; there is no useful browser
page.

1. Open the **Deco app** and sign in.
2. Tap **More** (bottom right) → **Advanced** → **IPv4**.
3. Tap **DHCP Server**.
4. Set the **DNS Address** (primary) to the guardian machine's
   address and tap **Save**.
5. Deco restarts its network to apply; give it a couple of
   minutes.

Menu wording shifts a little between Deco generations — if
*IPv4* isn't under Advanced on yours, look for **DHCP Server**
under **More → Advanced** directly; the field you want is always
the DHCP server's DNS address.

(Deco also offers a DNS field the other way — **More →
Internet Connection → IPv4 Connection → DNS Address** — but
that one is where the *Deco itself* asks, with devices still
asking the Deco. Use the DHCP Server field above: it is the
one that sends devices to the guardian by name.)

## How you know it worked

On the guardian machine, run the self-check:

```
python3 selfcheck.py
```

(In Docker: `docker compose exec home-dome python3 selfcheck.py`.)
It opens in plain words — *I am live. I can see N devices* —
and devices should appear by name as their leases renew;
restarting a device or toggling its Wi-Fi hurries it. If the
report names only the Deco, the WAN-side field got changed
instead — redo the DHCP Server steps above.
