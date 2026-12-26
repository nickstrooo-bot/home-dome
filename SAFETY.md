# SAFETY.md — the pre-flight checklist

Home Dome is built to be safe to run in a family's home and safe to
give away. Before any deployment, walk this list. If any box can't
be ticked, stop and fix that first.

## The rails (the design's hard limits)

- [ ] **Metadata only, forever.** The guardian records which names
      devices ask about, when, and whether the question was blocked.
      It never sees, stores, or inspects traffic content — no pages,
      no messages, no payloads. There is no code path that does
      anything else; check the code, that is the point of releasing
      it openly.
- [ ] **The household's log stays in the household.** No telemetry,
      no analytics, no cloud. The only outbound traffic in the
      design is (a) DNS lookups to the one upstream resolver the
      household chose at install — asked out loud, in plain
      language, including whether the road is encrypted (DNS over
      TLS) or in the clear; (b) alerts to the one webhook the
      household configured, if any; and (c) *only if the household
      turned it on*, the scheduled blocklist fetch: a plain fetch
      of public list files, carrying no account, no key, and
      nothing about the household. It is off by default, the
      installer discloses it at the moment of choice, and the
      offline USB import always exists instead. Everything else is
      files on the household's own machine.
- [ ] **No phone-home proof is current.** `python3 selftest.py`
      passes, including the socket-guard check: during the whole
      simulated week, no connection is attempted to anywhere except
      loopback. If you modify the code, the proof must pass again
      before the modified version runs in a home.
- [ ] **Blocking happens at the household's own door only.** The
      guardian answers questions asked of it, on the household's own
      network, by the household's own devices. It does not touch,
      scan, slow, or impersonate anything outside that door.
- [ ] **The lists are the household's.** Blocking policy lives in
      readable text files under `blocklists/`, grouped by plain
      categories, and the household's allowlist beats every list.
      Underneath sits the bundled snapshot of public curated lists
      (`lists/`): provenance and licences are recorded in
      `lists/PROVENANCE.md`, every file is integrity-checked before
      use, a snapshot that fails its check is refused whole with an
      alert, and the previous set is always kept for one-command
      rollback (`python3 lists.py rollback`). Nothing is blocked by
      a list the household cannot open and read.

## Data hygiene

- [ ] **No real household data in this tree.** The only household in
      the code, fixtures, and sample report is the fictional Hartley
      family of Millbrook. Grep before you share your copy: names,
      addresses, your real device names, your network's addresses.
      Your live `data/` directory is yours alone — never publish it.
- [ ] **The log is sensitive even though it is metadata.** A week of
      DNS questions sketches a household's habits: when people wake,
      what the TV watches, when the house is empty. Treat `data/`
      like a diary. It is protected by nothing but the machine it
      sits on, so the machine matters (see DEPLOY.md).
- [ ] **The diary expires.** Retention is on by default: detail
      rows older than eight weeks (`retention.detail_days`, 56)
      are folded into weekly counts — totals only, no domains —
      and deleted, automatically. Check the setting is still at a
      value the household chose knowingly, and know that the
      watchdog alerts before the disk can fill in any case.
- [ ] **Children's devices get named carefully.** The report speaks
      about devices, by the names you gave them. "Wren's tablet" in
      a fixture is fine; in a real house, consider whether the name
      in the report should be a child's name at all. "The blue
      tablet" protects exactly as well.

## Operational safety

- [ ] **The watchdog is running.** A guardian without its watchdog
      can die silently, and silent death is the one failure this
      project exists to refuse. Both systemd units, or both
      processes, always.
- [ ] **Failure is loud in both directions.** The watchdog alerts
      when the guardian dies and when it recovers, and the weekly
      report names any downtime in the week. If you test this by
      stopping the guardian (you should), expect both alerts.
- [ ] **Devices have fixed addresses.** The guardian recognises
      devices by the address your router gives them. Reserve
      addresses in the router for anything named in `config.json`,
      or a device that takes a new address will be greeted as a
      stranger. Being wrong in that direction is safe; the alert
      says why.
- [ ] **The failure mode is understood.** If the guardian machine
      dies and the router points only at it, the house loses DNS —
      loudly, which is deliberate (the alternative is filtering that
      silently stops). The installer makes the household pick this
      on purpose (*loud* vs. *soft fallback*) and records the
      choice; DEPLOY.md states what the fallback costs: questions
      that go to the fallback are not filtered or logged.
- [ ] **SafeSearch is a household choice, off by default.** If it
      is on, it applies to children's devices only, and all it does
      is answer their searches with a signpost to the services' own
      safe versions. It does not inspect searches, and it does not
      work on browsers that do their own encrypted DNS — nobody in
      the house should believe otherwise.
- [ ] **Port 53 is the only door.** The guardian binds DNS ports
      and nothing else. It has no web interface, no remote login, no
      admin panel to attack. Configuration is a file on the machine.

## The one-sentence test

If you can't honestly say **"everything this system does happens on
the household's own network, to the household's own devices, and the
worst of it is a blocked tracker and a plain-language report"** —
don't deploy it.
