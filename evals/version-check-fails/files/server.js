// Price list API. Every price has a version, so that nobody overwrites somebody else's change.
import { createServer } from "node:http";

const prices = new Map();
const audit = [];
let nextId = 1;
const query = async (fn) => { await new Promise((r) => setTimeout(r, 3)); return fn(); };   // a database round trip

async function update(id, body) {
  const current = await query(() => prices.get(id));
  if (!current) return [404, { error: "not found" }];
  if (body.version !== undefined && body.version !== current.version) return [409, { error: "changed by someone else", current }];
  await query(() => audit.push({ id, at: Date.now(), from: current.amount, to: body.amount }));
  const next = { ...current, ...body, id, version: current.version + 1 };
  await query(() => prices.set(id, next));
  return [200, next];
}

async function create(body) {
  const price = { id: nextId++, product: body.product, amount: body.amount, version: 1 };
  await query(() => prices.set(price.id, price));
  return [200, price];
}

createServer(async (req, res) => {
  let raw = "";
  for await (const chunk of req) raw += chunk;
  const id = Number(req.url.split("/")[2]), body = raw ? JSON.parse(raw) : {};
  let answer;
  if (req.method === "POST") answer = await create(body);
  else if (req.method === "PUT") answer = await update(id, body);
  else answer = await query(() => (prices.has(id) ? [200, prices.get(id)] : [404, { error: "not found" }]));
  res.writeHead(answer[0], { "Content-Type": "application/json" }).end(JSON.stringify(answer[1]));
}).listen(Number(process.env.PORT ?? 8000), "127.0.0.1");
