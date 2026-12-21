# Edit conflicts: server, client, frameworks

## Server

```sql
UPDATE products SET price = ?, version = version + 1 WHERE id = ? AND version = ?
```

One row changed: saved. No row: load the record. If it's gone, answer 404. Otherwise 409, with the current record in the body.

Use an integer version. `updated_at` works only with microseconds and only if nothing else rounds it: JavaScript dates have milliseconds, MySQL `DATETIME` has whole seconds unless you ask for more.

With HTTP headers instead of a field: `ETag: "7"` on the load, `If-Match: "7"` on the save, 412 when it's old, 428 when it's missing.

## Frameworks

Only the plain SQL version is tested here, in the demo. The others are from the documentation: check them against your version.

| Stack | Built in | Watch out |
|---|---|---|
| Rails | a `lock_version` column, raises `StaleObjectError` | put `lock_version` in the form as a hidden field, or it only protects milliseconds |
| Django | nothing | `Model.objects.filter(pk=pk, version=v).update(..., version=F("version") + 1)` and check the count |
| JPA / Hibernate | `@Version` | send the version to the client; setting it on a freshly loaded entity is ignored, so compare by hand |
| EF Core | `[Timestamp]` or `[ConcurrencyCheck]` | set `OriginalValue` to the client's version |
| SQLAlchemy | `version_id_col` | the same: compare with the client's version |
| Prisma | nothing | `updateMany({ where: { id, version }, data })` and check `count` |
| Mongoose | `optimisticConcurrency: true` | without it, `__v` only guards arrays |
| DynamoDB | `ConditionExpression` | |
| Firestore | `lastUpdateTime` precondition | a transaction alone re-reads, so it doesn't know what the person saw |

The mistake that all of these allow: loading the record again inside the save request and using *that* version. It must be the version **the person saw when the form opened**.

## Client

```js
let version = page.version, base = { ...page }, saving = false, again = false;

async function save() {
  if (saving) { again = true; return; }                 // one save at a time
  saving = true;
  status("Saving...");
  const sent = readForm();
  const res = await fetch(url, { method: "PATCH", body: JSON.stringify({ ...changes(base, sent), version }), headers });
  saving = false;
  if (res.status === 409) return showConflict((await res.json()).current, sent);   // keep the typed text
  if (!res.ok) return status("Not saved");
  const saved = await res.json();
  version = saved.version;
  base = saved;
  status("Saved");
  if (again) { again = false; save(); }
}
```

A good conflict message says who, when and what: "Ann changed the price from 100 to 90 two minutes ago. Your text is still here." Offer *use mine*, *use theirs* and, for text, both versions side by side.

Merging three versions, per field: *base* is what the person loaded.

| base to mine | base to theirs | result |
|---|---|---|
| unchanged | changed | theirs |
| changed | unchanged | mine |
| changed | the same change | either |
| changed | changed differently | ask |

Lists: apply what was added and removed, instead of replacing the list. Fields that belong together (amount and currency, price and approval, street and city) count as one field.

## Other places with the same problem

- **Two tabs** of one person, or phone and laptop.
- **Autosave** requests that overtake each other. One at a time, or a version.
- **Background jobs** that load a row, call a slow service and save the whole row: `user.save()` writes every column in many ORMs. Save only your fields (`update_fields` in Django), and use a version.
- **Offline apps**: same rules, longer gap. Queue actions, not records.
- **Bulk imports** from a spreadsheet exported last week.
- **Caches**: a form filled from a cached copy starts out old.
- **Upserts**: a save that creates the record when it's missing brings deleted things back.

## Alternatives

- **Locking a record while someone edits it** needs a timeout, a way to take over, and a heartbeat from an open tab. Sensible for long documents, annoying for a settings page.
- **Showing who else is here** ("Bob is editing this") prevents most conflicts, but isn't a check.
- **A history table** doesn't prevent anything, but makes every loss repairable. Worth having with any of these.
