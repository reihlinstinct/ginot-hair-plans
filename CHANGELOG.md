# Changelog

## 2027-01-01 - Usage summary rebuilt on a cron, not by request traffic

- The worker's `/stats/summary` cache is now rebuilt by a cron trigger every
  6 hours (`[triggers]` in `worker/wrangler.toml`) instead of only when a
  request finds the key expired. One summary costs one KV `list`, and the free
  plan's daily list quota is 1,000, so the daily count used to grow with the
  number of colos that missed the key. It is now 4 a day plus cold-cache
  fallbacks. The cache TTL goes from 6 h to 8 h so the key outlives the cron
  period. No change to what the endpoint returns. Deploying the worker is the
  owner's step (`npx wrangler deploy` in `worker/`), which registers the
  trigger.

## 2026-11-25 - Forum-stated objection deadline shown beside the computed one

- When a community forum summary states an objection deadline that differs
  from the computed one, the plans table now shows it under the computed
  deadline, labeled as the forum's statement and unverified
  (`data/forum_deadline_claims.json`). It never changes the displayed, sorted
  or API deadline. First entries: 101-1386671 and 101-1348069 (forum summary of
  18.11.2026: 4.12 and 5.12, computed: 16.12 and 9.12). The conflict is open:
  the signed deposit notices set no fixed date, they say two months from the
  later newspaper publication.

## 2026-11-24 - Street nicknames now find permit requests too

- The permit-requests table search now also matches the sourced alternative
  street names (for example "קינג גורג" finds a request on "המלך ג'ורג'"),
  the same way the plans table already did (#1105). The address shown is
  unchanged. Only streets in `street_aliases` (data/neighborhoods.json) are
  affected; no new aliases were added.

## 2026-11-23 - Translated status labels on the plan and permit tables

- Municipal plan statuses (8 values) and permit-request statuses (23 values) now
  show in the page language (ar, en, fr, ru, am) in the status chips, the plan
  legend and both status filters. The raw Hebrew value stays in `data-status`
  and drives filtering and colour, so nothing about matching changes. A status
  with no translation is shown as the source gives it. Machine translation,
  not yet read by a native speaker (the draft banner already says so).
- Mobile cards: status chips now wrap, so a long French or Russian label no
  longer squeezes the field label or overflows the card.
- The permit status filter keeps the label after the full list installs (the
  install rebuilds the select; it now maps the raw value to the label).
- Not translated: addresses, request subjects, request types and plan names
  (source data).
  Map popups and the sort order of the status options still use the raw Hebrew
  value (follow-up).

## 2026-11-23 - Credential-format scan in CI (#1141)

- New `Gitleaks` workflow (push and pull request): pinned `gitleaks-action` v3.0.0,
  read-only token, `persist-credentials: false`, no PR comments, no artifact
  upload, `--redact` so findings name rule, file and line but never the value.
  Free for a personal-account repo (no license key). `.gitleaks.toml` extends
  the default rules and allowlists only two test files that hold synthetic
  sentinels or a public key fingerprint. Listed in `data-automerge.yml`'s
  `workflow_run` so data PRs wait for it. No paid service, no other workflow
  changed. Scanner pinned to gitleaks 8.30.1 (the action default ignores the
  targeted allowlists). Limits: a PR is scanned by commit range (first 30
  commits) and merge commits are skipped; not a full-history audit.

## 2026-11-22 - Review-findings design: status wording (#454)

- `design/ai-review-findings.md`: review bodies are on main (not "proposed"), a
  long bullet is wrapped, and the diagram label covers an optional minor.
  Docs only; no enforcement change.

## 2026-11-22 - Review-thread report also lists review bodies (#454)

- The run summary gains a "Review bodies" table from each PR review: reviewer,
  state, whether it covers the current head, the verdict word, and the
  P0-P3 / Minor finding lines it wrote (lines saying none are skipped). It is
  observed text, not verification: nothing checks that a finding was fixed or
  rejected, and findings written as prose are not counted.
- Fails open like the thread section. Same read-only token; no enforcement,
  config, permissions, triggers or bot actions.

## 2026-11-22 - Review-findings design updated to current practice (#454)

- `design/ai-review-findings.md` and CONTRIBUTING: where findings come from
  now (Claude and Pally review bodies, Gemini; CodeRabbit's notices say it posts no
  reviews on this repo, a vendor statement not verified here),
  who verifies and what counts as Fixed or Rejected, the standing nonmaterial
  finding rule (tracked issue instead of a fix commit), and that unresolved
  threads are shown, not a blanket block. Docs only; no enforcement or config.

## 2026-11-22 - Stats KV write quota: documented limit and test (#1132)

- worker/README.md records the grounded free-quota behavior of the stats
  counters (drops counts, never fails requests) and corrects the summary cache
  TTL to the 3600 s the code uses. New worker test: with KV puts failing the
  public routes, /stats/event and /stats/summary still answer. No worker code
  change, no deploy.

## 2026-11-22 - Review-thread report: file paths, bot replies, observed markers (#454, #1127)

- The File column keeps underscores and dots in paths (only pipes and line
  breaks are neutralised).
- A thread whose only replies come from bots is shown as "bot-reply-only", not
  as answered. A reply holding a commit-like id or a rejection note shows an
  observed "Reply marker"; the report does not check that the fix or reason is
  real and does not read review bodies.
- An unwritable summary file or closed stdout no longer fails the run.
- Still informational: no enforcement, config, permissions or new triggers.

## 2026-11-22 - Review-thread report in the run summary (#454)

- New informational workflow `review-threads.yml` plus
  `scripts/ci/review_threads.py`: lists each PR review thread and whether it
  is resolved, answered or unanswered. Read-only token, no actions beyond
  checkout, never posts, resolves, commits or fails the PR. Unit tests added.
- No CodeRabbit config, path filters, Autofix, review trigger, paid usage or
  new permissions.

## 2026-11-22 - Review-bot findings soft gate (#454)

- PR template gains a durable six-item Tasks section (unchecked by default)
  and one checkbox: every review-bot finding is fixed (SHA) or rejected with
  a reason. CONTRIBUTING points to the rule.
- design/ai-review-findings.md status updated: soft gate adopted; bot config
  and path filters remain proposed, not applied.
- permit-recency design doc: a planned publication end signals the stage only
  (CodeRabbit #436 finding clarified). Docs only; no config, workflow,
  permission or behavior change.

## 2026-11-02 - Fail-closed permit mirror pagination

- Sort latest mirror rows by permit number and verify unique keys, order,
  stable totals and complete collection before writing either output.
- Reject transport failures without logging personal upstream responses.
- Add offset-overlap and output-preservation regression tests. No data refresh
  is included; previously staged mirror diffs need independent re-collection.

## 2026-11-01 - Public CLI help and packaged manuals (#720)

- Share public argument definitions between argparse help and generated Linux
  section-1 manuals for refresh, land-feed and read-only MCP.
- Add drift checking, custom-prefix manual installation and offline help tests.
- Existing defaults and runtime behavior remain unchanged; no workflow,
  publication, permission or data changes.

## 2026-10-29 - Unverified registry and Actions minute budget (#680)

- Add a registry of capabilities we rely on but have not proven, each with a
  verification command (`docs/operations/unverified-capabilities.md`).
- Add the stop-and-ask Actions minute budget and a read-only reporter,
  `scripts/ci/actions_budget.py`, with tests. No workflow, setting or secret
  change and no CI enforcement.
- Ideas adapted from OpenADLC (Apache-2.0); documentation read only, no code
  copied.

## 2026-10-28 - AI review process proposal (#645)

- Separate the review-process design and diagram from held tool configuration
  in #504. This is a proposal only, with no settings or enforcement change.

## 2026-10-28 - Reviewed data staging (#636, #564)

- Weekly, audit-result, Mavat and mirror collection now stop at a PR for review.
- Read-only shared pending checks prevent stacked weekly, Mavat, mirror and
  permit-feed data PRs; pending is a green notice, guard errors fail closed.
- Weekly reconciliation refreshes data.json through an explicit freshness opt-in.
- Add bypass-scanner and test-dependency regressions; retain normal merge,
  exact-head review, CI and eligible approval gates. Permit-feed successor
  routing remains held for #565.

## [0.2.1] - 2026-10-22

- #283: Fix random-area citywide popups; preserve displayed-plan boundary clicks

## [0.2.0] - 2026-10-22

- Semantic version baseline, bilingual release notes and visible footer version.
- Map matches visible table rows, live boundary controls and smallest-plan overlap selection.
- Permit filters restored, closed requests hidden by default.
- Per-review automatic sharing cards, favicon fallbacks and visible statistics bars.
- Checkpoint recovery and strict-branch publication fixes; regression evidence required for every Bug.
- Hebrew/English release notes: releases/0.2.0.md.


## 2026-10-22

- Optional mobile map below the tables: real representative plan points on OSM,
  table-filter sync, status colors and toggleable legend. Selected boundaries
  load live in the visitor browser; no stored boundary export (#253).

- Harden permit scan recovery: resume completed parcel checkpoints, persist
  detail progress, retry failed checkpoint writes and stop if no durable save
  is confirmed. Existing checkpoint format and scan schedule unchanged (#251).

Notable changes to the tracker and the public site. Every change also has an
issue + PR record in this repo.

## 2026-10-21

- Permit scan backfill doubled: two 280-parcel windows daily, 03:00 +
  09:00 UTC (06:00/12:00 Israel); same cursor/checkpoint logic, no
  double-scanning, enrichment runs share the single queue (#211, PR #212).

- Site restyled in the Ginot HaIr palette (navy/mint), owner-approved mockup (#154, PR #161).
- Plans table: inside/partial column hidden (filter kept); new "סקירת AI"
  column linking plans that have an AI-generated review (#162, PR #163).
- index.html slimmed: full plan rows ship as `rows.html`, full permit rows as
  `permits.html`, both fetched client-side; 20 embedded rows + noscript
  fallback each (#164 PR #165, #169 PR #171). Page weight 581KB -> ~64KB.
- AI reviews render as styled RTL site pages at build time from the repo .md;
  the column links them instead of raw GitHub markdown (#177, PR #178).
- Footer: GitHub link text shortened (#167, PR #168); "שינויים אחרונים" in a
  card like the urgent row (#175, PR #176).
- New combined About page: about text + data-sources table + datasets list
  (moved off the main page); sources.html redirects (#173 PR #174, #183 PR #184).
- Folder-driven `docs/index.json` for the datasets list, no dedicated Action
  (#152); client-side urgent row (#153); scan checkpointing to survive runner
  loss (#155).
- Early-stage permit enrichment backfill complete: 1,123/1,123 tiks (#145, PR #146).
- Parcel scan batch 500 -> 280 to fit the runner timeout (#147, PR #148).
- weekly-refresh publish: waits for a mergeable state and updates the PR
  branch (main can move during the long fetch); authenticates with the
  REFRESH_DISPATCH_TOKEN repo secret so refresh PRs trigger CI (#170, PRs
  #172, #181, #182).

## Earlier

- Public site, weekly refresh, diff/feed/badges, planner tracking - see git
  history and issues #1-#150.

## 2026-10-21 - open.json + API section
- `docs/open.json`: public static endpoint of open plans (still in the planning process; definition A: station_desc != "אישור"), each row with `in_objection_period`; regenerated on every refresh (issue: open plans API, owner request).
- About page: new "גישה לנתונים (API)" section documenting data.json / open.json / feed.xml / badge endpoints.

## 2026-10-21 - favicon, API worker, API docs
- Site favicon on all pages (issue #192, PR #193): stylised garden tree in the site palette (SVG + PNG + apple-touch-icon), regeneration script `scripts/make_favicon.py`.
- Read-only API query layer as a free Cloudflare Worker (issue #197, PR #198): `https://ginot-hair-api.reihlinstinct.workers.dev` - `/plans`, `/permits`, `/open`, `/status` with substring filters; CORS open; 5-min edge cache; best-effort rate limit. Node tests + CI job.
- README: new "Data API" section (English + Hebrew) documenting the static endpoints and the Worker with curl examples.

## 2026-10-21 - Cloudflare Pages mirror, quota-limited
- Cloudflare Pages mirror at https://ginot-hair-plans.pages.dev (GitHub-app integration on this repo only; reports builds as the "Cloudflare Pages" check run).
- Quota limiting (owner request): the mirror's production branch is `mirror`; the weekly-refresh publish step pushes main to `mirror` after merging, so the mirror builds only on the weekly refresh or a manual run - not on every push. PR previews disabled in the project's branch controls.
- README: "Mirrors" section documents the setup.

- Fix statistics bar charts: restore visible track/fill CSS with responsive label
  widths and text counts; regression checks at 390px and 1280px (#256).
