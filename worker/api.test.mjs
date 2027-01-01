import test from "node:test";
import assert from "node:assert/strict";
import worker, { filterPlans, filterPermits, handleRequest, refreshSummary, streetOf, isIsoDate, BadParam } from "./api.mjs";

const rows = [
  { pl_number: "101-1", pl_name: "שימור אבן שפרוט", station_desc: "הפקדה להתנגדויות/השגות",
    objection_deadline_derived_2m_from_publication: "2026-12-09" },
  { pl_number: "101-2", pl_name: "בניין מגורים", station_desc: "אישור" },
  { pl_number: "101-3", pl_name: "תוספת קומה", station_desc: "בבדיקה תכנונית",
    objection_deadline_derived_2m_from_publication: "2026-11-01" },
];
const permits = [
  { tik_num: "2024-1", address: "עמק רפאים 12 מושבה גרמנית", status: "בטיפול", sugbakasha: "דירה" },
  { tik_num: "2024-2", address: "לינקולן 5", status: "אושר", sugbakasha: "תוספת" },
];

test("filterPlans open=1 keeps only non-approved", () => {
  const out = filterPlans(rows, new URLSearchParams("open=1"));
  assert.deepEqual(out.map((r) => r.pl_number), ["101-1", "101-3"]);
});

test("filterPlans status/q/before", () => {
  assert.equal(filterPlans(rows, new URLSearchParams("status=הפקדה")).length, 1);
  assert.equal(filterPlans(rows, new URLSearchParams("q=שפרוט"))[0].pl_number, "101-1");
  assert.deepEqual(
    filterPlans(rows, new URLSearchParams("before=2026-11-30")).map((r) => r.pl_number),
    ["101-3"]);
});

test("filterPermits street/status/type", () => {
  assert.equal(filterPermits(permits, new URLSearchParams("street=רפאים"))[0].tik_num, "2024-1");
  assert.equal(filterPermits(permits, new URLSearchParams("status=אושר"))[0].tik_num, "2024-2");
  assert.equal(filterPermits(permits, new URLSearchParams("type=דירה")).length, 1);
});

const stub = () => Promise.resolve(new Response(
  JSON.stringify({ generated: "2026-10-21", rows, permits }), { status: 200 }));

test("handleRequest /plans?open=1 end-to-end with stubbed upstream", async () => {
  const resp = await handleRequest(new Request("https://x.workers.dev/plans?open=1"), stub);
  assert.equal(resp.headers.get("access-control-allow-origin"), "*");
  const body = await resp.json();
  assert.equal(body.count, 2);
  assert.equal(body.generated, "2026-10-21");
});

test("handleRequest /status and unknown route", async () => {
  const s = await (await handleRequest(new Request("https://x.workers.dev/status"), stub)).json();
  assert.deepEqual(s, { generated: "2026-10-21", plans: 3, permits: 2 });
  const nf = await handleRequest(new Request("https://x.workers.dev/nope"), stub);
  assert.equal(nf.status, 404);
});

// --- Anonymous usage stats (issue #821) -------------------------------------
function fakeKv() {
  const m = new Map();
  return {
    async get(k) { return m.has(k) ? m.get(k) : null; },
    async put(k, v) { m.set(k, v); },
    async list({ prefix }) {
      return { list_complete: true,
               keys: [...m.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) };
    },
  };
}

test("/stats/event validates keys server-side against the data dictionary", async () => {
  const env = { STATS: fakeKv() };
  const post = (b) => new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b) });
  // Dictionary from the stubbed data.json: plan name "שימור אבן שפרוט",
  // street "עמק רפאים", mispar "2024-1", statuses, types.
  assert.equal((await handleRequest(post({ e: "search", k: "שימור אבן שפרוט" }), stub, env)).status, 202);
  assert.equal((await handleRequest(post({ e: "permits_search", k: "עמק רפאים" }), stub, env)).status, 202);
  assert.equal((await handleRequest(post({ e: "search", k: "other" }), stub, env)).status, 202);
  // Free text that is NOT in the dictionary is coerced to "other", never stored raw.
  assert.equal((await handleRequest(post({ e: "search", k: "משה לוי 0501234567" }), stub, env)).status, 202);
  assert.equal((await handleRequest(post({ e: "hack", k: "x" }), stub, env)).status, 400);
  assert.equal((await handleRequest(post({ e: "search", k: "x".repeat(61) }), stub, env)).status, 400);
  assert.equal((await handleRequest(post({ e: "search", k: "bad<script>" }), stub, env)).status, 400);
  const sum = await (await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env)).json();
  assert.equal(sum.events.search["שימור אבן שפרוט"], 1);
  assert.equal(sum.events.permits_search["עמק רפאים"], 1);
  assert.equal(sum.events.search.other, 2); // the explicit "other" + coerced free text
  assert.ok(!sum.events.search["משה לוי 0501234567"]);
});

test("/stats/event buffers writes in-isolate, so KV outages still return 202", async () => {
  const env = { STATS: {
    async get() { throw new Error("kv down"); },
    async put() { throw new Error("kv down"); },
    async list() { return { list_complete: true, keys: [] }; },
  } };
  const r = await handleRequest(new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ e: "search", k: "other" }) }), stub, env);
  assert.equal(r.status, 202);
  assert.deepEqual(await r.json(), { recorded: true });
});

test("/stats/event flushes buffered counts into KV on the first request", async () => {
  const kv = fakeKv();
  const env = { STATS: kv };
  const post = (b) => new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b) });
  const today = new Date().toISOString().slice(0, 10);
  const key = "stats:v1:" + today + ":search:other";
  await handleRequest(post({ e: "search", k: "other" }), stub, env);
  assert.equal(await kv.get(key), "1"); // first request in an isolate flushes
  await handleRequest(post({ e: "search", k: "other" }), stub, env);
  assert.equal(await kv.get(key), "1"); // second post stays buffered in-isolate
  const sum = await (await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env)).json();
  // The summary merges this isolate's pending count, so both posts show.
  assert.equal(sum.events.search.other, 2);
});

test("/stats/summary waits for a forced flush: reads and merge are one serialized slot", async () => {
  // Regression: the summary used to read KV first and merge in-flight counts
  // afterwards, so a flush put landing between the two made a count vanish
  // from the summary for the whole cache TTL. Now the flush and the
  // summary's reads+merge run as serialized slots on one per-isolate chain.
  const m = new Map();
  const slow = () => new Promise((r) => setTimeout(r, 20));
  const kv = {
    async get(k) { await slow(); return m.has(k) ? m.get(k) : null; },
    async put(k, v) { await slow(); m.set(k, v); },
    async list({ prefix }) {
      await slow();
      return { list_complete: true,
               keys: [...m.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) };
    },
  };
  const env = { STATS: kv };
  const post = () => new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json", "cf-connecting-ip": "10.20.0.1" },
      body: JSON.stringify({ e: "search", k: "other" }) });
  const today = new Date().toISOString().slice(0, 10);
  const key = "stats:v1:" + today + ":search:other";
  await handleRequest(post(), stub, env); // first request: immediate flush
  const waits = [];
  const ctx = { waitUntil(p) { waits.push(p); } };
  // Enough buffered posts to force a flush; with ctx it is NOT awaited, so
  // its slow KV puts are still in flight when the summary GET arrives.
  for (let i = 0; i < 25; i++) await handleRequest(post(), stub, env, ctx);
  const r = await handleRequest(new Request("https://x.workers.dev/stats/summary",
    { headers: { "cf-connecting-ip": "10.20.0.1" } }), stub, env, ctx);
  const sum = await r.json();
  assert.equal(sum.events.search.other, 26); // first flush + forced flush
  await Promise.all(waits);
  assert.equal(await kv.get(key), "26"); // nothing lost, nothing double-counted
});

test("a summary cannot interleave with a forced flush's read-modify-write", async () => {
  // The flush's put is parked while the summary reads the old value, then
  // lands before the merge: without the chain the count is in neither KV
  // (as read) nor the in-flight map (already cleared) - summary undercounts.
  const m = new Map();
  let releasePut = null;
  const kv = {
    async get(k) {
      if (k.endsWith(":search:other2")) await new Promise((r) => setTimeout(r, 30));
      return m.has(k) ? m.get(k) : null;
    },
    async put(k, v) {
      // Park the forced flush's put of the target key: the first flush
      // wrote "1", so a re-put while the stored value is still "1" is it.
      if (k.endsWith(":search:other") && m.get(k) === "1") {
        await new Promise((r) => { releasePut = r; });
      }
      m.set(k, v);
    },
    async list({ prefix }) {
      return { list_complete: true,
               keys: [...m.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) };
    },
  };
  const env = { STATS: kv };
  const post = (k) => new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json", "cf-connecting-ip": "10.20.0.2" },
      body: JSON.stringify({ e: "search", k }) });
  const today = new Date().toISOString().slice(0, 10);
  const key = "stats:v1:" + today + ":search:other";
  await handleRequest(post("other"), stub, env); // immediate flush: put 1
  m.set("stats:v1:" + today + ":search:other2", "3"); // a later key, read slowly
  const waits = [];
  const ctx = { waitUntil(p) { waits.push(p); } };
  for (let i = 0; i < 25; i++) await handleRequest(post("other"), stub, env, ctx); // forced flush, put parked
  const sumP = handleRequest(new Request("https://x.workers.dev/stats/summary",
    { headers: { "cf-connecting-ip": "10.20.0.2" } }), stub, env, ctx);
  // The summary is either mid-reads (old code) or queued behind the flush
  // (chain). Wait for the flush's put to actually park (a slow runner may
  // reach it late), then land it mid-summary - the racy interleaving.
  for (let i = 0; i < 200 && !releasePut; i++) await new Promise((r) => setTimeout(r, 5));
  await new Promise((r) => setTimeout(r, 10));
  if (releasePut) releasePut();
  const sum = await (await sumP).json();
  assert.equal(sum.events.search.other, 26);
  assert.equal(sum.events.search.other2, 3);
  await Promise.all(waits);
  assert.equal(await kv.get(key), "26");
});

test("overlapping forced flushes cannot lose counts (serialized via the chain)", async () => {
  // 50 buffered posts trigger two forced flushes; with slow KV both used to
  // read the same cur and the later put won, losing 25 counts.
  const m = new Map();
  const slow = () => new Promise((r) => setTimeout(r, 20));
  const kv = {
    async get(k) { await slow(); return m.has(k) ? m.get(k) : null; },
    async put(k, v) { await slow(); m.set(k, v); },
    async list({ prefix }) {
      return { list_complete: true,
               keys: [...m.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) };
    },
  };
  const env = { STATS: kv };
  const post = () => new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json", "cf-connecting-ip": "10.20.0.3" },
      body: JSON.stringify({ e: "search", k: "other" }) });
  const today = new Date().toISOString().slice(0, 10);
  const key = "stats:v1:" + today + ":search:other";
  await handleRequest(post(), stub, env); // first request: immediate flush
  const waits = [];
  const ctx = { waitUntil(p) { waits.push(p); } };
  for (let i = 0; i < 50; i++) await handleRequest(post(), stub, env, ctx); // two forced flushes
  await Promise.all(waits);
  assert.equal(await kv.get(key), "51"); // 1 + 25 + 25, no lost updates
});

test("the forced flush fires at 25 buffered event counts, not at ~13", async () => {
  // by_src counts one per post too; if the threshold sums both buffers it
  // fires after ~13 posts. Only event counts count toward the threshold.
  const kv = fakeKv();
  const env = { STATS: kv };
  const post = () => new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json", "cf-connecting-ip": "10.20.0.4" },
      body: JSON.stringify({ e: "search", k: "other" }) });
  const today = new Date().toISOString().slice(0, 10);
  const key = "stats:v1:" + today + ":search:other";
  await handleRequest(post(), stub, env); // immediate flush
  const waits = [];
  const ctx = { waitUntil(p) { waits.push(p); } };
  for (let i = 0; i < 24; i++) await handleRequest(post(), stub, env, ctx);
  assert.equal(await kv.get(key), "1"); // 24 buffered event counts: no flush yet
  await handleRequest(post(), stub, env, ctx); // the 25th forces a flush
  await Promise.all(waits);
  assert.equal(await kv.get(key), "26");
});

test("/stats/summary covers only the last 30 days, not the 37-day TTL", async () => {
  const kv = fakeKv();
  await kv.put("stats:v1:2000-01-01:search:old", "7"); // far outside the window
  const today = new Date().toISOString().slice(0, 10);
  await kv.put("stats:v1:" + today + ":search:new", "3");
  const sum = await (await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, { STATS: kv })).json();
  assert.equal(sum.events.search.new, 3);
  assert.equal(sum.events.search.old, undefined);
  assert.equal(sum.days, 30);
});

test("/stats/summary tolerates a KV list failure", async () => {
  const env = { STATS: {
    async get() { return null; },
    async put() {},
    async list() { throw new Error("kv down"); },
  } };
  const r = await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env);
  assert.equal(r.status, 200);
  assert.deepEqual((await r.json()).events, {});
});

test("/stats/summary is cached in a single KV key with a TTL (issue #990)", async () => {
  let lists = 0;
  const puts = [];
  const kv = fakeKv();
  const today = new Date().toISOString().slice(0, 10);
  await kv.put("stats:v1:" + today + ":search:x", "5");
  const env = { STATS: { get: kv.get,
    async put(k, v, o) { puts.push({ k, o }); return kv.put(k, v, o); },
    async list(o) { lists++; return kv.list(o); } } };
  const r1 = await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env);
  assert.equal(r1.headers.get("cache-control"), "public, max-age=900");
  assert.equal((await r1.json()).events.search.x, 5);
  const cachePut = puts.find((p) => p.k === "stats:v1:summary-cache");
  assert.ok(cachePut, "summary stored in the cache key");
  assert.equal(cachePut.o.expirationTtl, 28800);
  const r2 = await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env);
  assert.equal((await r2.json()).events.search.x, 5);
  assert.equal(lists, 1); // second call served from the KV cache, no KV list
});

test("/stats/summary does not cache a partial summary after a KV list failure", async () => {
  const m = new Map();
  const env = { STATS: {
    async get(k) { return m.has(k) ? m.get(k) : null; },
    async put(k, v) { m.set(k, v); },
    async list() { throw new Error("kv down"); },
  } };
  const r = await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env);
  assert.equal(r.status, 200);
  assert.deepEqual((await r.json()).events, {});
  assert.ok(!m.has("stats:v1:summary-cache"), "failed list result must not be cached");
});

test("the scheduled handler rebuilds the cache key with a TTL longer than the cron period", async () => {
  // #990 follow-up: the cron (wrangler.toml [triggers], every 6h) rebuilds the
  // summary, so the daily KV list count is the cron's 4, not one per cache-miss
  // wave. The TTL has to outlive the period or the key dies between ticks and
  // the request path lists again.
  const puts = [];
  const kv = fakeKv();
  const today = new Date().toISOString().slice(0, 10);
  await kv.put("stats:v1:" + today + ":search:x", "5");
  let lists = 0;
  const env = { STATS: { get: kv.get,
    async put(k, v, o) { puts.push({ k, v, o }); return kv.put(k, v, o); },
    async list(o) { lists++; return kv.list(o); } } };
  let waited = null;
  const ret = worker.scheduled({ cron: "0 */6 * * *" }, env, { waitUntil(p) { waited = p; } });
  assert.ok(waited, "the scheduled handler hands its work to waitUntil");
  assert.deepEqual(await waited, { ok: true });
  assert.deepEqual(await ret, { ok: true });
  const p = puts.find((x) => x.k === "stats:v1:summary-cache");
  assert.ok(p, "the cron writes the summary cache key");
  assert.equal(p.o.expirationTtl, 28800);
  assert.ok(p.o.expirationTtl > 6 * 3600, "TTL must outlive the 6h cron period");
  assert.equal(JSON.parse(p.v).events.search.x, 5);
  assert.equal(lists, 1);
  // A request after the cron rebuild is served from that key: no second list.
  const r = await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env);
  assert.equal(r.status, 200);
  assert.equal((await r.json()).events.search.x, 5);
  assert.equal(lists, 1, "the cron-warmed cache keeps requests off the list path");
});

test("the scheduled handler never caches a partial summary", async () => {
  const m = new Map();
  const env = { STATS: {
    async get(k) { return m.has(k) ? m.get(k) : null; },
    async put(k, v, o) { m.set(k, v); },
    async list() { throw new Error("kv down"); },
  } };
  assert.deepEqual(await refreshSummary(env), { ok: false });
  assert.ok(!m.has("stats:v1:summary-cache"), "failed list result must not be cached");
});

test("the scheduled handler survives a missing or failing STATS binding", async () => {
  // A cron tick must never throw: an exception here is an unhandled rejection
  // in the worker, and the trigger has nothing to answer anyway.
  assert.deepEqual(await refreshSummary({}), { ok: false });
  const env = { STATS: {
    async get() { return null; },
    async put() { throw new Error("KV put() limit exceeded for the day."); },
    async list() { return { list_complete: true, keys: [] }; },
  } };
  assert.deepEqual(await refreshSummary(env), { ok: false });
});

test("an exhausted KV write quota drops counts only: public routes and the summary still answer (#1026 limit)", async () => {
  // Free plan: puts fail once the daily write quota is gone while reads and
  // lists still work. Measured behavior to keep: requests are never failed by
  // the stats code, counts for the rest of the day are dropped, and because the
  // summary cache cannot be stored every uncached summary call lists again.
  let lists = 0;
  const kv = fakeKv();
  const today = new Date().toISOString().slice(0, 10);
  await kv.put("stats:v1:" + today + ":search:x", "5");
  const env = { STATS: { get: kv.get,
    async put() { throw new Error("KV put() limit exceeded for the day."); },
    async list(o) { lists++; return kv.list(o); } } };
  const pub = await handleRequest(new Request("https://x.workers.dev/status?src=site"), stub, env);
  assert.equal(pub.status, 200);
  const ev = await handleRequest(new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ e: "search", k: "other" }) }), stub, env);
  assert.equal(ev.status, 202);
  const s1 = await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env);
  assert.equal(s1.status, 200);
  assert.equal((await s1.json()).events.search.x, 5);
  const listsAfterFirst = lists;
  await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env);
  assert.ok(lists > listsAfterFirst, "no cache could be written, so the next summary lists again");
});

test("/stats/event tags the caller (src) and /stats/summary reports by_src", async () => {
  const env = { STATS: fakeKv() };
  const post = (b) => new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b) });
  assert.equal((await handleRequest(post({ e: "search", k: "other", src: "site" }), stub, env)).status, 202);
  assert.equal((await handleRequest(post({ e: "search", k: "other", src: "mirror" }), stub, env)).status, 202);
  // Unknown src is coerced to "other"; a missing src (old clients) is also
  // "other" - only the explicit tag or a site Referer counts as "site".
  assert.equal((await handleRequest(post({ e: "search", k: "other", src: "evil<script>" }), stub, env)).status, 202);
  assert.equal((await handleRequest(post({ e: "search", k: "other" }), stub, env)).status, 202);
  // The summary call itself is counted too (no src, no Referer -> "other").
  const sum = await (await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, env)).json();
  assert.equal(sum.events.search.other, 4);
  assert.deepEqual(sum.by_src, { site: 1, mirror: 1, other: 3 });
});

test("GET callers are counted per source: explicit ?src= or Referer classification", async () => {
  const env = { STATS: fakeKv() };
  const get = (path, headers = {}) =>
    handleRequest(new Request("https://x.workers.dev" + path, { headers }), stub, env);
  // A mirror calling with an explicit tag.
  assert.equal((await get("/status?src=mirror")).status, 200);
  // The about page tags itself explicitly (browsers send origin-only
  // Referer cross-origin, so a path heuristic would never fire).
  assert.equal((await get("/status?src=about",
    { referer: "https://reihlinstinct.github.io/ginot-hair-plans/about.html" })).status, 200);
  // A plain site page.
  assert.equal((await get("/status",
    { referer: "https://reihlinstinct.github.io/ginot-hair-plans/" })).status, 200);
  // No tag, no Referer: "other". An explicit tag beats the Referer.
  assert.equal((await get("/status")).status, 200);
  assert.equal((await get("/status?src=mcp",
    { referer: "https://reihlinstinct.github.io/ginot-hair-plans/" })).status, 200);
  const sum = await (await get("/stats/summary?src=mirror")).json();
  assert.deepEqual(sum.by_src, { mirror: 2, about: 1, site: 1, other: 1, mcp: 1 });
});

test("/stats/summary recomputes when the cached value is corrupt", async () => {
  const kv = fakeKv();
  const today = new Date().toISOString().slice(0, 10);
  await kv.put("stats:v1:" + today + ":search:x", "4");
  await kv.put("stats:v1:summary-cache", "{not json");
  const r = await handleRequest(new Request("https://x.workers.dev/stats/summary"), stub, { STATS: kv });
  assert.equal(r.status, 200);
  assert.equal((await r.json()).events.search.x, 4);
});

test("OPTIONS preflight allows POST with content-type", async () => {
  const r = await handleRequest(new Request("https://x.workers.dev/stats/event", { method: "OPTIONS" }), stub, {});
  assert.equal(r.status, 200);
  assert.match(r.headers.get("access-control-allow-methods"), /POST/);
  assert.match(r.headers.get("access-control-allow-headers"), /content-type/);
});

test("stats endpoints are rate limited like the query endpoints", async () => {
  const env = { STATS: fakeKv() };
  const ip = "203.0.113.99";
  const mk = () => new Request("https://x.workers.dev/stats/event",
    { method: "POST", headers: { "content-type": "application/json", "cf-connecting-ip": ip },
      body: JSON.stringify({ e: "search", k: "other" }) });
  let last;
  for (let i = 0; i < 120; i++) last = await handleRequest(mk(), stub, env);
  assert.equal(last.status, 202);
  assert.equal((await handleRequest(mk(), stub, env)).status, 429);
});

test("/stats/event without KV returns 503; POST to other routes still 405", async () => {
  const r = await handleRequest(new Request("https://x.workers.dev/stats/event",
    { method: "POST", body: "{}" }), fetch, {});
  assert.equal(r.status, 503);
  const r2 = await handleRequest(new Request("https://x.workers.dev/plans", { method: "POST" }), fetch, {});
  assert.equal(r2.status, 405);
});

test("streetOf strips house numbers (the shared client/server street rule)", () => {
  assert.equal(streetOf("עמק רפאים 12 מושבה גרמנית"), "עמק רפאים");
  assert.equal(streetOf("לינקולן 5"), "לינקולן");
  assert.equal(streetOf(""), "");
});

// The upstream may drift: every query route must retain the privacy boundary.
test("query routes never echo unknown private or nested fields", async () => {
  const secret = "SYNTHETIC_PRIVATE_SENTINEL";
  const privateFields = { planner_note: secret, phone: secret, national_id: secret,
    baaleiInyanList: [secret], tracking_state: secret, future_private: secret };
  const unsafe = () => Promise.resolve(new Response(JSON.stringify({
    generated: "2026-11-06", definition: "public", count: 1,
    rows: [{ ...rows[0], ...privateFields, land_status: { secret } }],
    permits: [{ ...permits[0], ...privateFields, status: [secret] }],
    plans: [{ ...rows[0], ...privateFields, pl_area_dunam: { secret } }],
    future_private: secret,
  })));
  for (const route of ["/plans", "/permits", "/open"]) {
    const resp = await handleRequest(new Request("https://x.workers.dev" + route), unsafe);
    assert.equal(resp.status, 200);
    const text = await resp.text();
    assert.ok(!text.includes(secret), route);
    assert.ok(text.includes(route === "/permits" ? "2024-1" : "101-1"));
  }
});

test("/open count matches sanitized public plan rows", async () => {
  const unsafe = () => Promise.resolve(new Response(JSON.stringify({
    generated: "2026-11-06", count: 4,
    plans: [null, "malformed", [], { pl_number: "101-1" }],
  })));
  const resp = await handleRequest(new Request("https://x.workers.dev/open"), unsafe);
  const data = await resp.json();
  assert.equal(data.count, data.plans.length);
  assert.equal(data.count, 1);
  assert.deepEqual(data.plans, [{ pl_number: "101-1" }]);
});

test("/permits q matches published tik_num and address after public projection", async () => {
  const permit = { tik_num: "2026/0001.01", address: "רחוב לבדיקה 1", status: "בטיפול" };
  const upstream = () => Promise.resolve(new Response(JSON.stringify({
    generated: "2026-11-06", rows: [], permits: [permit],
  })));
  for (const query of ["2026/0001.01", "0001", "רחוב לבדיקה"]) {
    const url = new URL("https://x.workers.dev/permits");
    url.searchParams.set("q", query);
    const data = await (await handleRequest(new Request(url), upstream)).json();
    assert.equal(data.count, 1, query);
    assert.equal(data.permits[0].tik_num, permit.tik_num);
  }
  assert.deepEqual(filterPermits([permit], new URLSearchParams("q=not-found")), []);
});

test("filterPlans before= reads the 2m field, not the legacy 60d field", () => {
  const two = [{ pl_number: "X-1", station_desc: "הפקדה",
    objection_deadline_derived_60d_from_publication: "2026-03-16",
    objection_deadline_derived_2m_from_publication: "2026-03-15" }];
  assert.equal(filterPlans(two, new URLSearchParams("before=2026-03-15")).length, 1);
  assert.equal(filterPlans(two, new URLSearchParams("before=2026-03-14")).length, 0);
});

test("before= accepts only a real zero-padded ISO date", () => {
  for (const ok of ["2026-12-09", "2028-02-29"]) assert.equal(isIsoDate(ok), true, ok);
  for (const bad of ["2026-12-9", "notadate", "2026-13-01", "2026-02-30", "2027-02-29", "", "2026-12-09x", " 2026-12-09"])
    assert.equal(isIsoDate(bad), false, bad);
  assert.throws(() => filterPlans(rows, new URLSearchParams("before=2026-12-9")), BadParam);
  assert.throws(() => filterPlans(rows, new URLSearchParams("before=notadate")), BadParam);
  // absent or valid still filters as before
  assert.equal(filterPlans(rows, new URLSearchParams("")).length, 3);
  assert.deepEqual(
    filterPlans(rows, new URLSearchParams("before=2026-12-09")).map((r) => r.pl_number),
    ["101-1", "101-3"]);
});

test("/plans?before= with an invalid date is a 400 that is not cached", async () => {
  for (const bad of ["2026-12-9", "notadate"]) {
    const resp = await handleRequest(new Request(`https://x.workers.dev/plans?before=${bad}`), stub);
    assert.equal(resp.status, 400);
    assert.equal(resp.headers.get("cache-control"), "no-store");
    assert.match((await resp.json()).error, /before/);
  }
  const ok = await handleRequest(new Request("https://x.workers.dev/plans?before=2026-12-09"), stub);
  assert.equal(ok.status, 200);
  assert.equal((await ok.json()).count, 2);
});

test("error responses are no-store, successes keep the 5 minute cache", async () => {
  const fail = () => Promise.resolve(new Response("x", { status: 503 }));
  const e502 = await handleRequest(new Request("https://x.workers.dev/plans"), fail);
  assert.equal(e502.status, 502);
  assert.equal(e502.headers.get("cache-control"), "no-store");
  const e404 = await handleRequest(new Request("https://x.workers.dev/nope"), stub);
  assert.equal(e404.status, 404);
  assert.equal(e404.headers.get("cache-control"), "no-store");
  const e405 = await handleRequest(new Request("https://x.workers.dev/plans", { method: "PUT" }), stub);
  assert.equal(e405.status, 405);
  assert.equal(e405.headers.get("cache-control"), "no-store");
  const ok = await handleRequest(new Request("https://x.workers.dev/plans"), stub);
  assert.equal(ok.status, 200);
  assert.equal(ok.headers.get("cache-control"), "public, max-age=300");
});

test("before= that is present but empty is treated as absent, not as an invalid date", async () => {
  assert.equal(filterPlans(rows, new URLSearchParams("before=")).length, 3);
  const resp = await handleRequest(new Request("https://x.workers.dev/plans?before="), stub);
  assert.equal(resp.status, 200);
  assert.equal((await resp.json()).count, 3);
});
