---
name: last-save-wins
description: Stop people from silently overwriting each other's changes (lost updates, edit conflicts, stale forms, optimistic locking, ETag / If-Match, version columns). Use when writing or reviewing edit forms, settings pages, admin panels, PUT/PATCH endpoints, autosave, offline sync, collaborative or shared records, or stock and counters changed from a form, and on "my changes disappeared", "it said Saved but it's gone", "two people editing at once", "autosave overwrites newer text", or "we have version checks but edits still vanish". Lets two people edit the same record in every way that matters, lists each change that vanished while both were told OK, and proves none do after the fix.
---

# last-save-wins

Ann and Bob open the same product. Ann changes the price and saves. Bob, whose form is five minutes old, fixes a typo and saves. His form still has the old price in it, so Ann's change is gone. Both saw "Saved". Nothing is logged, and nobody finds out until a customer pays the wrong price.

This isn't about milliseconds. The gap is as long as a form stays open. A transaction or a lock around the save doesn't help, because Bob read the record long before.

The script is `scripts/savecheck.py` (Python 3.8+, standard library only, any OS). The app can be in any language.

## Workflow

### 1. Find what gets edited

List every record that more than one person, tab, device or job can change: edit forms, settings, admin pages, autosave, sync, background jobs that write to the same rows. For each, read the **client** too: does it send the whole form or only changed fields, does it send a version, and what does it do when a save is refused?

### 2. Let two people edit

```bash
python scripts/savecheck.py --serve "python app.py --port {port}" \
  --create 'POST /products {"name": "Lamp", "price": 100, "stock": 10, "tags": ["new"]}' \
  --load "GET /products/{id}" --save "PUT /products/{id}" --send all --delete "DELETE /products/{id}" \
  --edits 'different fields: {"price": 90} | {"name": "Desk lamp"}' \
  --edits 'both add a tag: {"tags+": "sale"} | {"tags+": "led"}' \
  --together 'approved while the price changes: {"price": 900} | {"approved": true}'
```

- `--send all` or `--send changed`: **set it to what the real client does**.
- `--version FIELD` or `--etag` if the client sends one back.
- `--edits 'name: {first person} | {second person}'`. `"tags+"` adds to a list, `"stock+": -1` changes a number.
- `--together` is for fields that only make sense together: nobody should approve a price they haven't seen.

It adds some situations by itself: an older autosave that arrives late, saving something that was deleted, two saves at the same moment, and a client that sends no version.

**LOST** means a change is gone and everyone was told OK. **told** means the second person got a conflict, and saving after a reload worked.

### 3. Fix

1. **A version on every record**, sent with the load and returned with the save.
2. **Check it inside the write**: `UPDATE ... SET ..., version = version + 1 WHERE id = ? AND version = ?`, then look at the number of changed rows. A check first and a write afterwards lets two simultaneous saves through.
3. **Refuse a save without a version** (428), or old clients keep overwriting.
4. **Answer 409 (or 412 with ETags) with the current record**, so the client can show what changed.
5. **The client**: keep what the person typed, say who changed what, let them choose. Take the new version after each successful save. Send one autosave at a time. Never say "Saved" before the answer.
6. **Merge when it's safe**: if the other person changed different fields, the client may apply this person's fields to the fresh record and save again without asking. Not for fields that belong together.
7. **Actions instead of values** for counters and lists: `POST /stock/adjust {"by": -1}` with `SET stock = stock - 1`, add-tag and remove-tag. Then there's nothing to conflict.

Built-in support per framework, and client code, are in [references/conflicts.md](references/conflicts.md).

**Don't** call these fixes: sending only the changed fields (helps with different fields, nothing else), a transaction or row lock around the save, comparing `updated_at` in whole seconds, or a client that answers a conflict by taking the newest version and sending the same form again.

### 4. Run it again

Same situations, with `--version` or `--etag`. It must end with `OK`. Test the client by hand or in a browser: open two tabs, save in both, and read what the second one says.

### 5. Report

```
                                  before    first fix (only changed fields)    after (version in the write)
changes lost without a word       7 of 8    6 of 8                             0 of 9
```

Name the situations in the user's words. Say that changes already lost can't be found again without a history table, and suggest one if the data matters.

## Writing new code

Every edit endpoint gets a version from the start. Adding it later means dealing with clients that don't send one. Run savecheck before calling it done.

## Scope

- Tests the API the way the client uses it, not the client's own code. Read that separately.
- Real-time editing of the same text by several people needs a different tool (CRDTs such as Yjs, or operational transformation).
- Two requests that fight over the last item in stock are a different race, without a form in between.
