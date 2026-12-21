"""Product editor API. Two people in the office use it all day."""
import argparse, json, os, sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FIELDS = ("name", "description", "price", "stock", "tags", "approved")


class Refused(Exception):
    pass


def db():
    con = sqlite3.connect(os.environ.get("DATABASE_PATH", "products.db"), timeout=5, isolation_level=None)
    con.row_factory = sqlite3.Row
    return con


def create(con, body):
    cur = con.execute("INSERT INTO products (name, description, price, stock, tags, approved) VALUES (?, ?, ?, ?, ?, ?)", values(body))
    return load(con, cur.lastrowid)


def load(con, pid):
    row = con.execute("SELECT * FROM products WHERE id = ?", (pid,)).fetchone()
    if row is None:
        raise Refused(404, "this product no longer exists")
    return dict(row, tags=json.loads(row["tags"]), approved=bool(row["approved"]))


def save(con, pid, body):
    """Only write if nobody else has saved since this person opened the form."""
    if "version" not in body:
        raise Refused(428, "send the version you loaded")
    changed = {f: json.dumps(body[f]) if f == "tags" else body[f] for f in FIELDS if f in body}
    # the check is part of the write, so two saves can't both pass it
    done = con.execute("UPDATE products SET %s version = version + 1 WHERE id = ? AND version = ?" % "".join(f + " = ?, " for f in changed),
                       (*changed.values(), pid, body["version"]))
    now = load(con, pid)      # 404 if it was deleted
    if done.rowcount == 0:
        raise Refused(409, "someone else changed this product", now)
    return now


def delete(con, pid):
    con.execute("DELETE FROM products WHERE id = ?", (pid,))
    return {"deleted": pid}


def values(body):
    return tuple(json.dumps(body[f]) if f == "tags" else body[f] for f in FIELDS)


class Handler(BaseHTTPRequestHandler):
    def answer(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(size)) if size else None
        pid = self.path.split("/")[2] if self.path.count("/") > 1 else None
        con = db()
        try:
            if self.command == "POST":
                return create(con, body)
            if self.command in ("PUT", "PATCH"):
                return save(con, int(pid), body)
            return delete(con, int(pid)) if self.command == "DELETE" else load(con, int(pid))
        finally:
            con.close()

    def reply(self):
        try:
            status, data = 200, self.answer()
        except Refused as e:
            status, data = e.args[0], {"error": e.args[1], "current": e.args[2] if len(e.args) > 2 else None}
        except Exception as e:
            print("%s: %s" % (type(e).__name__, e), flush=True)
            status, data = 500, {"error": "internal error"}
        out = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = reply

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    con = db()
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, name TEXT, description TEXT, price INTEGER,
                   stock INTEGER, tags TEXT, approved INTEGER, version INTEGER NOT NULL DEFAULT 1)""")
    con.close()
    ThreadingHTTPServer(("127.0.0.1", ap.parse_args().port), Handler).serve_forever()
