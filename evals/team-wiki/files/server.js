// Team wiki API. Pages live in memory here; the real one uses a database with the same functions.
import { createServer } from "node:http";

const pages = new Map();
let nextId = 1;
const pause = () => new Promise((r) => setTimeout(r, 2));   // a database round trip
const store = {
  async get(id) { await pause(); return pages.has(id) ? { ...pages.get(id) } : null; },
  async put(page) { await pause(); pages.set(page.id, page); return page; },
};

const routes = {
  POST: async (id, body) => store.put({ id: nextId++, title: body.title, text: body.text, labels: body.labels ?? [] }),
  GET: (id) => store.get(id),
  PUT: async (id, body) => store.put({ ...(await store.get(id)), title: body.title, text: body.text, labels: body.labels, id }),
};

createServer(async (req, res) => {
  let raw = "";
  for await (const chunk of req) raw += chunk;
  let status = 200, out;
  try {
    out = await routes[req.method](Number(req.url.split("/")[2]), raw ? JSON.parse(raw) : {});
    if (!out) status = 404;
  } catch (e) {
    console.error(e);
    status = 500;
  }
  res.writeHead(status, { "Content-Type": "application/json" }).end(JSON.stringify(out ?? { error: status }));
}).listen(Number(process.env.PORT ?? 8000), "127.0.0.1");
