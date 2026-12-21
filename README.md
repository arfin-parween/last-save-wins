# last-save-wins

**Day 29 of [30 Days of Claude Skills](https://github.com/arfin-parween/30-days-of-claude-skills)**

![Before and after: when two people edit the same product, a change was lost without a word in 7 of 8 situations; sending only the changed fields still lost 6 of 8; with a version checked inside the write, 0](assets/before-after.png)

9:00. Ann and Bob both open the same product.<br>
9:03. Ann changes the price from 100 to 90. *Saved.*<br>
9:05. Bob fixes a typo in the name. *Saved.*

**The price is 100 again.** Bob's form was filled at 9:00, and saving sends the whole form. Nobody got an error and nothing is in the log. Ann finds out when a customer complains.

A database transaction doesn't help: the gap is as long as Bob's form is open. Tests don't find it either, because they only ever have one person.

`last-save-wins` makes Claude **let two people edit the same record** in every way that matters, and list each change that disappeared while both were told "Saved".

## The demo

A product editor ([`before/app.py`](examples/products/before/app.py)): load, edit, `PUT` the form back.

```
$ bash examples/products/check.sh before

different fields                   LOST      price is 100, was saved as 90
the same field                     LOST      price is 120, was saved as 90
both add a tag                     LOST      tags lost "sale"
both sell one                      LOST      stock is 9, should be 8
approved while the price changes   LOST      price is 100, was saved as 900
an older autosave arrives late     LOST      description is "hel", the last thing typed was "hello"
one deletes it, the other saves    told      404
both save at the same moment       LOST      30 of 30 times both were told OK, and one was overwritten

BROKEN: in 7 of 8 situations a change was lost and everyone was told OK.
```

### The first fix: only send what changed

[`first-fix/app.py`](examples/products/first-fix/app.py) is the obvious repair. The form sends only the fields that were edited, and the server writes only those, in a transaction.

```
different fields                   kept      both changes are there
the same field                     LOST      price is 120, was saved as 90
both add a tag                     LOST      tags lost "sale"
both sell one                      LOST      stock is 9, should be 8
approved while the price changes   LOST      both saved, but the second person decided on what the first one changed: {"price": 900, "approved": true}
an older autosave arrives late     LOST      description is "hel", the last thing typed was "hello"
...
BROKEN: in 6 of 8 situations a change was lost and everyone was told OK.
```

**It fixes the one situation from the bug report and none of the others.** Look at the approval: Bob approved a price of 100. Ann had just changed it to 900. Now the shop has an approved price of 900 that nobody approved, and no field was overwritten at all.

### The fix

[`after/app.py`](examples/products/after/app.py) gives every product a version number. The form sends back the version it loaded, and the check is part of the write:

```python
con.execute("UPDATE products SET ..., version = version + 1 WHERE id = ? AND version = ?", ...)
```

No row changed? Then someone else was faster, and the answer is `409` with the current product, so the app can show Bob what happened and keep what he typed.

```
different fields                   told      409, then saved after a reload
the same field                     told      409, then saved after a reload
both add a tag                     told      409, then saved after a reload
both sell one                      told      409, then saved after a reload
approved while the price changes   told      409, then saved after a reload
an older autosave arrives late     told      the newer text stays
one deletes it, the other saves    told      404
both save at the same moment       told      one of them, 30 of 30 times
a client that sends no version     told      428

OK: in all 9 situations every change was kept, or the person was told.
```

| | before | first fix (only changed fields) | after (version checked in the write) |
|---|---|---|---|
| changes lost without a word | **7 of 8** | **6 of 8** | 0 of 9 |
| a price nobody approved | **possible** | **possible** | refused |
| two saves at the same moment, both "OK" | **30 of 30** | **30 of 30** | 0 of 30 |

(The ninth situation, a client that sends no version, only exists once there are versions.)

Run it yourself (Python 3.8+, nothing to install, a few seconds; on Windows, in Git Bash):

```bash
git clone https://github.com/arfin-parween/last-save-wins
cd last-save-wins
bash examples/products/check.sh before      # or first-fix, or after
```

## How it works

[`scripts/savecheck.py`](scripts/savecheck.py):

1. Starts your app with an empty throwaway database and creates a record.
2. Two people load it. Each edits something and saves **the way your real client does**: the whole form or only the changes, with or without a version or ETag.
3. Reads the record again. If a change is gone and both saves said OK, it's **LOST**. If the second person was refused, it reloads, repeats the edit, saves, and checks that both changes are there now.
4. Tries what people forget: autosaves that arrive in the wrong order, deleted records, two saves at the same instant, and clients that don't send a version.
5. Exits 1 if anything was lost in silence.

The app can be in any language. One of the evals is a Node price list that **already has version checks** and still loses changes about once a day: the check and the write are two steps, a missing version is accepted, and the web page answers every conflict by sending the same form again. [The reference](references/conflicts.md) has the browser side (keep the text, one save at a time, how to merge) and what Rails, Django, JPA, EF Core, Prisma, Mongoose and others offer.

It triggers on edit forms, autosave and `PUT`/`PATCH` endpoints, and on *"my changes disappeared"*, *"it said Saved but it's gone"* or *"two people editing at once"*.

## Install

**Claude Code** (all projects):

```bash
git clone https://github.com/arfin-parween/last-save-wins ~/.claude/skills/last-save-wins
```

For one project only, clone it into `.claude/skills/last-save-wins` inside that project. To update: `git -C ~/.claude/skills/last-save-wins pull`

**Claude.ai**: download the repo as a ZIP (Code → Download ZIP) and upload it under Settings → Capabilities → Skills.

## Requirements and limits

- Python 3.8+, standard library only. The app must run locally and speak JSON over HTTP.
- It tests the server. Whether the web page shows the conflict well is for Claude and you to check in two browser tabs.
- For several people typing in the same text at the same time, use a tool made for that, such as Yjs.
- Related: [at-once](https://github.com/arfin-parween/at-once) (Day 15) is about requests that collide within milliseconds. This one is about forms that were open for minutes.

## Contributing

Contributions are welcome, including your first one. [CONTRIBUTING.md](CONTRIBUTING.md) shows how to set up and check a change.

## License

MIT
