#!/usr/bin/env python3
"""Let two people edit the same record at the same time, and see whose changes disappear.

    python savecheck.py --serve "python app.py --port {port}" \\
      --create 'POST /products {"name": "Lamp", "price": 100, "stock": 10, "tags": ["new"]}' \\
      --load "GET /products/{id}" --save "PUT /products/{id}" --send all \\
      --edits 'different fields: {"price": 90} | {"name": "Desk lamp"}' \\
      --edits 'both add a tag: {"tags+": "sale"} | {"tags+": "led"}'

Both people open the record. The first one saves, then the second one, whose copy is now old.
Fine: both changes are there, or the second person is told (409, 412). Broken: both saves say OK and a change is gone.

Standard library only. Exit code 1 if a change is lost without anyone being told.
"""
import argparse, copy, http.client, json, os, re, shlex, shutil, socket, subprocess, sys, tempfile, threading, time

TOLD = (404, 409, 410, 412, 428)


def split(cmd):
    parts = shlex.split(cmd, posix=os.name != "nt")
    parts = [p[1:-1] if len(p) > 1 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    return [shutil.which(parts[0]) or parts[0]] + parts[1:]


def request(spec):
    m = re.fullmatch(r"\s*([A-Z]+)\s+(\S+)(?:\s+(.*))?", spec, re.S)
    if not m:
        sys.exit("cannot read %r (METHOD /path {json})" % spec)
    return m.groups()


class Api:
    def __init__(self, a, port):
        self.a, self.port = a, port
        self.headers = dict(h.split(":", 1) for h in a.header)

    def call(self, method, path, body=None, extra=None):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            h = {"Content-Type": "application/json", **{k.strip(): v.strip() for k, v in self.headers.items()}, **(extra or {})}
            con.request(method, path, None if body is None else json.dumps(body).encode(), h)
            r = con.getresponse()
            text = r.read().decode("utf-8", "replace")
            try:
                data = json.loads(text) if text else None
            except ValueError:
                data = text
            return r.status, data, r.headers
        finally:
            con.close()

    def new(self):
        method, path, body = request(self.a.create)
        status, data, _ = self.call(method, path, json.loads(body or "{}"))
        if not 200 <= status < 300 or not isinstance(data, dict) or self.a.id not in data:
            sys.exit("--create failed: %d %s" % (status, str(data)[:300]))
        return data[self.a.id]

    def load(self, rid):
        method, path, _ = request(self.a.load.replace("{id}", str(rid)))
        return self.call(method, path)


class Person:
    """Has the record open in a form, and saves it the way the app's own client does."""

    def __init__(self, api, rid):
        self.api, self.rid = api, rid
        status, self.seen, headers = api.load(rid)
        if status != 200 or not isinstance(self.seen, dict):
            sys.exit("--load failed: %d %s" % (status, str(self.seen)[:300]))
        self.etag = headers.get("ETag")
        self.form = copy.deepcopy(self.seen)
        self.changed = {}

    def edit(self, edits):
        for key, value in edits.items():
            if key.endswith("+"):
                key = key[:-1]
                value = self.form[key] + (value if isinstance(self.form[key], (int, float)) else [value])
            self.form[key] = self.changed[key] = value
        return self

    def save(self, versioned=True):
        a = self.api.a
        body = dict(self.form if a.send == "all" else self.changed)
        extra = {}
        if a.version:
            body.pop(a.version, None)
            if versioned:
                body[a.version] = self.seen.get(a.version)
        if a.etag and versioned:
            if not self.etag:
                sys.exit("--etag: the load answer has no ETag header")
            extra["If-Match"] = self.etag
        method, path, _ = request(a.save.replace("{id}", str(self.rid)))
        return self.api.call(method, path, body, extra)[0]


def ok(status):
    return 200 <= status < 300


def missing(edits, start, now, twice=None):
    """Which of these edits can't be found in the record?"""
    gone = []
    for key, value in edits.items():
        if key.endswith("+"):
            key = key[:-1]
            if isinstance(value, (int, float)):
                want = start[key] + value + (twice or {}).get(key + "+", 0)
                if now.get(key) != want:
                    gone.append("%s is %s, should be %s" % (key, now.get(key), want))
            elif value not in now.get(key, []):
                gone.append("%s lost %s" % (key, json.dumps(value, ensure_ascii=False)))
        elif now.get(key) != value:
            gone.append("%s is %s, was saved as %s" % (key, json.dumps(now.get(key), ensure_ascii=False), json.dumps(value, ensure_ascii=False)))
    return gone


class Check:
    def __init__(self, a, api):
        self.a, self.api, self.lost, self.total = a, api, 0, 0

    def line(self, name, verdict, detail=""):
        self.total += 1
        self.lost += verdict == "LOST"
        print("%-34s %-9s %s" % (name[:34], verdict, detail), flush=True)

    def crash(self, status, name):
        if status >= 500 or (400 <= status and status not in TOLD):
            sys.exit("%s: the save failed with %d; fix the request or the app first" % (name, status))

    def pair(self, spec, together=False):
        name, _, rest = spec.partition(": ")
        one, _, two = rest.partition(" | ")
        try:
            one, two = json.loads(one), json.loads(two)
        except ValueError:
            sys.exit("cannot read %r ('name: {json} | {json}')" % spec)
        rid = self.api.new()
        ann, bob = Person(self.api, rid), Person(self.api, rid)
        start = ann.seen
        first = ann.edit(one).save()
        self.crash(first, name)
        if not ok(first):
            sys.exit("%s: the first save, with a fresh copy, was refused with %d" % (name, first))
        second = bob.edit(two).save()
        self.crash(second, name)
        now = self.api.load(rid)[1]
        gone = missing(one, start, now, two if ok(second) else None)
        if ok(second):
            gone += [g for g in missing(two, start, now, one) if g not in gone]
        if gone:
            return self.line(name, "LOST", "; ".join(gone) + ("" if ok(second) else " (although the second save was refused)"))
        if ok(second):
            if together:
                return self.line(name, "LOST", "both saved, but the second person decided on what the first one changed: %s" % json.dumps(
                    {k: now.get(k) for k in list(one) + list(two)}, ensure_ascii=False))
            return self.line(name, "kept", "both changes are there")
        again = Person(self.api, rid).edit(two).save()       # told, so: reload, do it again, save
        now = self.api.load(rid)[1]
        gone = missing(one, start, now, two) + missing(two, start, now, one)
        same = {k.rstrip("+") for k in one if not k.endswith("+")} & {k.rstrip("+") for k in two}
        if not ok(again) or (gone and not same):
            return self.line(name, "LOST", "told (%d), but saving again after a reload gives %d; %s" % (second, again, "; ".join(gone)))
        self.line(name, "told", "%d, then saved after a reload" % second)

    def late(self, edits):
        """Autosave: the older save of the same person arrives after the newer one."""
        (key, values), = edits.items()
        rid = self.api.new()
        me = Person(self.api, rid)
        older = copy.deepcopy(me)
        older.edit({key: values[0]})
        me.edit({key: values[1]})
        new, old = me.save(), older.save()
        self.crash(new, "late save"), self.crash(old, "late save")
        now = self.api.load(rid)[1].get(key)
        self.line("an older autosave arrives late", "LOST" if now != values[1] else "kept" if ok(old) else "told",
                  "%s is %s, the last thing typed was %s" % (key, json.dumps(now), json.dumps(values[1])) if now != values[1] else
                  "the newer text stays")

    def deleted(self, edits):
        rid = self.api.new()
        bob = Person(self.api, rid)
        method, path, _ = request(self.a.delete.replace("{id}", str(rid)))
        status = self.api.call(method, path, None, {"If-Match": bob.etag} if self.a.etag else None)[0]
        if not ok(status):
            sys.exit("--delete failed with %d" % status)
        saved = bob.edit(edits).save()
        self.crash(saved, "delete")
        back = self.api.load(rid)[0]
        if not ok(saved):
            self.line("one deletes it, the other saves", "told", "%d" % saved)
        else:
            self.line("one deletes it, the other saves", "LOST", "the save says OK, and the record is " + ("back" if back == 200 else "gone"))

    def instant(self, key, rounds=30):
        """Both saves arrive at the same moment. A check that isn't part of the write lets both through."""
        silent = 0
        for i in range(rounds):
            rid = self.api.new()
            people = [Person(self.api, rid), Person(self.api, rid)]
            gate, status = threading.Barrier(2), [0, 0]

            def go(n):
                people[n].edit({key: "person %d" % n})
                gate.wait()
                status[n] = people[n].save()
            threads = [threading.Thread(target=go, args=(n,)) for n in (0, 1)]
            [t.start() for t in threads], [t.join() for t in threads]
            [self.crash(s, "same moment") for s in status]
            silent += ok(status[0]) and ok(status[1])
        self.line("both save at the same moment", "LOST" if silent else "told",
                  "%d of %d times both were told OK, and one was overwritten" % (silent, rounds) if silent else "one of them, %d of %d times" % (rounds, rounds))

    def blind(self, key):
        rid = self.api.new()
        ann, bob = Person(self.api, rid), Person(self.api, rid)
        ann.edit({key: "by ann"}).save()
        status = bob.edit({key: "by bob"}).save(versioned=False)
        self.line("a client that sends no version", "LOST" if ok(status) else "told",
                  "accepted, and it overwrote the other change" if ok(status) else "%d" % status)

    def run(self):
        a = self.a
        for spec in a.edits:
            self.pair(spec)
        for spec in a.together:
            self.pair(spec, together=True)
        start = self.api.load(self.api.new())[1]
        text = a.text or next((k for k, v in start.items() if isinstance(v, str) and k not in (a.id, a.version)), None)
        if text:
            self.late({text: ["hel", "hello"]})
        if a.delete and text:
            self.deleted({text: "changed"})
        if text:
            self.instant(text)
            if a.version or a.etag:
                self.blind(text)
        print()
        if self.lost:
            print("BROKEN: in %d of %d situations a change was lost and everyone was told OK." % (self.lost, self.total))
            return 1
        print("OK: in all %d situations every change was kept, or the person was told." % self.total)
        return 0


def main():
    ap = argparse.ArgumentParser(description="Two people edit the same record: whose changes disappear?")
    ap.add_argument("--serve", required=True, help="command that starts your app; {port} is filled in")
    ap.add_argument("--create", required=True, help="'POST /products {json}', must return the id")
    ap.add_argument("--load", required=True, help="'GET /products/{id}'")
    ap.add_argument("--save", required=True, help="'PUT /products/{id}'; the body is built by --send")
    ap.add_argument("--delete", help="'DELETE /products/{id}'")
    ap.add_argument("--send", choices=["all", "changed"], default="all", help="what the app's client sends: the whole form, or only changed fields")
    ap.add_argument("--version", metavar="FIELD", help="field with the version the person loaded; sent back with the save")
    ap.add_argument("--etag", action="store_true", help="the client sends the loaded ETag as If-Match")
    ap.add_argument("--edits", action="append", default=[], metavar="'NAME: {A} | {B}'",
                    help="what each person changes; \"tags+\": \"x\" adds to a list, \"stock+\": -1 to a number")
    ap.add_argument("--together", action="append", default=[], metavar="'NAME: {A} | {B}'",
                    help="like --edits, for fields that only make sense together (price and approval): the second person must be told")
    ap.add_argument("--text", help="a text field for the autosave test (default: the first one)")
    ap.add_argument("--id", default="id", help="name of the id field")
    ap.add_argument("--header", action="append", default=[], help="'Authorization: Bearer ...'")
    ap.add_argument("--db-env", default="DATABASE_PATH", help="env var given the path of an empty throwaway SQLite file")
    a = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    tmp = tempfile.mkdtemp(prefix="savecheck-")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(os.environ, PORT=str(port), PYTHONUNBUFFERED="1", **{a.db_env: os.path.join(tmp, "app.db")})
    log = open(os.path.join(tmp, "log"), "wb+")
    proc = subprocess.Popen(split(a.serve.replace("{port}", str(port))), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    try:
        end = time.time() + 20
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), 0.5).close()
                break
            except OSError:
                if proc.poll() is not None or time.time() > end:
                    log.seek(0)
                    sys.exit("the app did not start:\n" + log.read().decode("utf-8", "replace")[-1500:])
                time.sleep(0.05)
        return Check(a, Api(a, port)).run()
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        log.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
