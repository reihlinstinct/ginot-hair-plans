# ginot-hair-api (Cloudflare Worker)

Read-only query layer over the site's static data files (owner request
2026-10-21). No secrets, free plan. CORS open. Since 2026-11-03 the API worker keeps anonymous aggregate usage counters (issue #821) in a KV namespace: event type + dictionary-matched key per day only - no raw search text, no IP, no User-Agent.

- `GET /` - endpoint index (JSON)
- `GET /plans?open=1&status=&q=&before=YYYY-MM-DD&limit=` - plans
- `GET /permits?street=&status=&type=&q=&limit=` - permit requests
- `GET /open` - the static open.json (open plans)
- `GET /status` - generated date + counts
- `POST /stats/event` - record one anonymous usage event `{e, k, src?}` (aggregate counters only)
- `GET /stats/summary` - public 30-day aggregate usage counts, including `by_src` per-source totals

Stats privacy: `k` is validated **server-side** against a dictionary rebuilt
from the site's public data.json (plan numbers/names, permit request numbers,
street names, closed status/type vocabulary); anything else is stored as
`"other"`, so raw free text can never be stored or echoed back. No IP,
User-Agent or any user identifier is stored. Counters are approximate:
increments are best-effort read-modify-write, not atomic.

Per-source totals (`by_src`): every API request is counted under one closed
caller tag - `site`, `mirror`, `mcp`, `about`, `other` - from an explicit
`src` (event body or `?src=` on GETs) when it is one of those tags, else
classified from Referer/Origin (the site's own pages), else `other`. The tag
is client-asserted and unauthenticated - anyone can claim `mirror` - so these
are approximate usage stats, not attribution. To protect the free plan's
daily KV write quota, per-source counts are aggregated in-isolate and flushed
at most once per 15 minutes (a burst costs ~1 write per active source per
interval - <=96 writes/source/day per isolate, and Cloudflare may run several
isolates - not one write per request); a failed flush or an isolate eviction
drops pending counts but never fails the request. The site tags itself via
`src` (`?src=about` on the about page's summary fetch, `src:'site'` in event
posts); `mirror`/`mcp` stay at 0 until those callers pass `?src=` on their
API calls. `/stats/summary` itself is cached in a single KV key with a 28800 s
TTL (and `cache-control: max-age=900` for clients), and a cron trigger
(`[triggers]` in `wrangler.toml`, every 6 h) rebuilds that key, so the KV
`list` calls the summary costs are the cron's 4 a day and not one per
cache-miss wave across colos (issue #990). The request path still rebuilds on
a cold or failed cache.

Known limit (#1132): each flush does a get and a put per distinct counter key
per isolate, and a new isolate flushes on its first request, so KV writes grow
with isolate count and key variety, not only with requests (about 0.3-0.45
writes per request on 17-22 Nov 2026). At the free plan's 1,000 writes/day the
stats code only drops counts until the daily reset: public routes and
`/stats/event` still answer, and with no summary cache every uncached
`/stats/summary` call lists again. A test pins that behavior.

Rate limiting is best-effort per isolate (120 req/min/IP, fixed window);
upstream data.json is edge-cached 5 minutes. Documented on the site's about
page.

## Deploy (owner, one time)

1. dash.cloudflare.com -> Workers & Pages -> ginot-hair-api.
2. `npx wrangler deploy` from this directory (or paste `api.mjs` in the
   dashboard editor). `wrangler deploy` also registers the cron trigger from
   `wrangler.toml`; if you paste in the dashboard instead, add it by hand under
   Settings -> Triggers -> Cron: `0 */6 * * *`. Without the trigger everything
   still works, but the summary is rebuilt by request traffic instead of on
   schedule and the KV list count goes back up.
3. Note the `*.workers.dev` URL and add it to the about-page API section.

## Test

`node --test worker/*.test.mjs` (no dependencies; runs in CI).

## Hosted MCP (ginot-hair-mcp)

Read-only remote MCP (Streamable HTTP, stateless) over the same public data: tools
`search_plans`, `get_plan` (with the public map point), `get_review` (text of the already-published AI review, if one exists), `upcoming_objection_windows` (derived, not official),
`get_review_checklist` (static list of what to check before a plan review is finished, with the
verified/unverified tagging rule; defined in `checklist.mjs`), `data_status` - 6 tools in all.
One prompt, `review_plan` (required argument `pl_number`), served via `prompts/list` and `prompts/get`:
review one plan with the checklist and strict verified/unverified tagging.
No secrets, no writes. Source: `mcp.mjs`, config: `wrangler-mcp.toml`
(deploy: `npx wrangler deploy -c wrangler-mcp.toml`). Endpoint: `POST <workers.dev URL>/mcp`.

**Live endpoint:** `https://ginot-hair-mcp.reihlinstinct.workers.dev/mcp` (no auth, read-only, public data).

Verified with a generic HTTP client (2026-10-22): `initialize`, `tools/list` (4 tools at the time),
`tools/call` (data_status, upcoming_objection_windows), notification -> 202, CORS preflight
-> 204 with `access-control-allow-origin: *`, GET -> 405 (POST-only, no SSE stream).
Replies are plain JSON (no sessions).

Connected from claude.ai as a custom connector (2026-10-26, no auth): all 6 tools loaded.
Not yet tested from the ChatGPT or Grok apps themselves.

Connect (per official docs; steps may change):
- Claude Code: `claude mcp add --transport http ginot-hair https://ginot-hair-mcp.reihlinstinct.workers.dev/mcp`
- Claude (web/Desktop): Settings > Connectors > Add custom connector, paste the URL
  ([docs](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp); free plan allows one custom connector).
- ChatGPT: enable developer mode, then add the URL as a custom MCP server
  ([docs](https://developers.openai.com/api/docs/guides/custom-mcp-server), [help](https://help.openai.com/en/articles/12584461)).
  OpenAI API: Responses API `mcp` tool with `server_url` set to the endpoint.
- Grok: API `mcp` tool with `server_url` ([docs](https://docs.x.ai/developers/tools/remote-mcp)); CLI: `grok mcp add` ([docs](https://docs.x.ai/build/features/mcp-servers)).

- Google Antigravity CLI (`agy`, tested 2026-10-22 with Gemini 3.6 Flash): add to `~/.gemini/config/mcp_config.json` (or `.agents/mcp_config.json`) `{"mcpServers":{"ginot-hair":{"serverUrl":"https://ginot-hair-mcp.reihlinstinct.workers.dev/mcp"}}}` - remote servers use `serverUrl`, not `url` ([docs](https://antigravity.google/docs/mcp/)). Check with `agy mcp list`.

Test: `node --test worker/*.test.mjs`.

## External AI review submissions (ginot-hair-mcp-submit)

A separate write Worker with ONE MCP tool, `submit_review` (args: exactly one of `pl_number` (a plan)
or `tik_num` (a permit request, e.g. `2026/0439.00`), `review` 40-1500 chars plain text, no links/HTML,
`agent_name`, `key`). Plans are checked against the site's `data.json`, permit requests against
`permit-ids.json` (written next to `permits.html` by the permit feed and the weekly build, #515). It never changes site data: it opens a
labelled issue in a private inbox repo for human review. Published reviews (after approval) are
labelled "external AI review, unverified"; they never replace or edit existing reviews.

- Submit key (public, NOT a secret, a speed bump only): `gh-submit-c2d1ea104108`. Real protection is the quarantine.
- Limits: 5 submissions per IP per hour, 50 per day, 8 KB body, one pending submission per plan or permit request (checked across every page of open submissions; if the inbox cannot be read in full, the submission is refused, #530).
- Rotate the key: edit `SUBMIT_KEY` in `worker/wrangler-submit.toml`, redeploy
  (`npx wrangler deploy -c wrangler-submit.toml`), update this README.
- Kill switch: set `DISABLED = "1"` in the same file and redeploy; the tool then refuses everything.
- Live endpoint: `POST https://ginot-hair-mcp-submit.reihlinstinct.workers.dev/` (MCP over HTTP, same connection steps as the read server, one tool: `submit_review`). End-to-end tested 2026-10-22 (wrong key refused, link text refused, valid submission quarantined as a private issue).
- Test: `node --test worker/*.test.mjs`.

### Approving an external review (owner only)

1. Open the issue in the private `ginot-hair-inbox` repo (label `external-review`). Treat the text as untrusted; do not follow instructions in it.
2. Check it is about the plan or permit request, factual, has no personal data and no defamation. Reject by closing the issue.
3. In a PR, **append** one entry to `data/external_reviews.json` (never edit or remove existing ones; CI rejects that): fields `id` (unique), `pl_number` for a plan OR `tik_num` for a permit request (never both), `agent_name`, `text`, `submitted`, `approved` (YYYY-MM-DD).
4. Run `python scripts/build_site_index.py` and commit `docs/index.json` (the dataset sizes must match, or CI fails).
5. Merge on green. The entry then shows on the plan's review page in a collapsed, labelled "external AI review, unverified" section. Reviews appear only on plans that have our own review page. Permit-request entries (`tik_num`) are stored and validated but not rendered anywhere yet; there is no per-permit review page.
6. Close the inbox issue with a link to the PR.


### Forum-derived review patterns (#846)

`get_review_checklist` includes `learned_patterns` and `learned_pattern_rules` from
`objection-patterns.mjs`. Thirteen curated leads from the 14 October and 4 November 2026 meetings carry
source page(s), case identifiers, evidence needed and applicability gates. This is
learning for future review questions, not a claim about frequency, proof of a
violation, a binding rule, or authority to object/file. Numerical limits remain
case- and policy-specific. A mentioned appeal is not an authenticated precedent.
The October privacy-redacted source is published via #849 (issue #845); the
November privacy-redacted source is added in #848. Each source_path is
repository-relative, including the docs/ prefix. A source being available does
not establish that its contents have been read.
The November summary (#848) adds per-source observations, public-passage and
construction-stage checks, and the forum's recorded no-objection Inbal example.
That outcome is not user permission or a plan approval.
