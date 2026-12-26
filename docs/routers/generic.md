# A plain router with a settings page (the generic guide)

For any router that opens a settings page in a browser and isn't
covered by a family guide: an older router, a small-brand router,
or one your computer shop installed.

## The steps

1. Connect a computer or phone to the router's network (a cable
   is calmest).
2. Open a browser and go to the router's address. The common ones
   are `192.168.1.1`, `192.168.0.1` and `192.168.1.254`. The right
   one is printed on the router's sticker, usually next to words
   like "admin", "GUI" or "gateway".
3. Sign in. The sticker usually carries the username and password
   too, unless someone changed them.
4. Find the page that hands out addresses. It is almost always
   labelled one of: **LAN**, **DHCP Server**, **Local Network**,
   or **Network > LAN**. You are looking for a section with an
   address pool ("starting address … ending address") — that is
   the DHCP page.
5. On that page, find **DNS Server**, **Primary DNS**, or
   **Static DNS**. Type the guardian machine's address into the
   first field. Leave the second field empty — unless you chose
   the *soft fallback* at install time, in which case the second
   field is where your old DNS goes, knowing that anything a
   device asks there is neither filtered nor written down (your
   review card says which you chose).
6. If there is a separate setting called **DNS relay**, **DNS
   proxy** or **DNS rebind** on the same page: turn relay/proxy
   **off** if you can. With it on, the router answers devices
   itself and forwards quietly, and every question arrives at
   the guardian wearing the router's address — the guardian then
   sees one device instead of your household. (Some routers
   can't turn it off; the ISP gateway guide covers that case.)
7. Save or Apply. The router may restart; give it a minute.

## How you know it worked

On the guardian machine, run the self-check:

```
python3 selfcheck.py
```

(In Docker, the same check is
`docker compose exec home-dome python3 selfcheck.py`.) It opens
in plain words — *I am live. I can see N devices* — and N should
grow toward the number of devices in your house as they renew
and rejoin. A name you recognise in the weekly report is the
other proof. If the self-check says it can see only one device
and that device is the router, your router is relaying (step 6)
— filtering still works, but the report has lost its names until
relay is off.

## If the words aren't there

Menus vary more than any guide can chase. The three places DNS
hides, in order: the **DHCP/LAN** page (what you want), the
**Internet/WAN** page (the router's own resolver — changing it
helps only if the router forwards devices' questions to it,
which relay-style routers do), and an **Advanced** section with
either name. If there is genuinely no DNS field anywhere, your
router is in the locked-down class — the ISP gateway guide's
workarounds are yours too.
