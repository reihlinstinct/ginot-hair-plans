# Reviewed data publication

## Weekly refresh (#564)

The weekly-refresh workflow fetches public data, renders the site and opens a
PR. It stops there. A successful fetch or green CI is not approval to publish.
Existing generated files stay in that PR until merged. Do not rerun the fetch
just to complete a merge or deploy an already-merged result.

Scanner data-refresh PRs merge without review via the guarded data automerge
once required checks are green at the exact head, while DATA_AUTOMERGE_ENABLED
is true (owner policy 19.11.2026, recorded in CONTRIBUTING.md). The guard is
fail closed: data-only paths, JSON sanity, a secrets/PII scan and exact-head
green CI. Code and workflow changes keep the normal independent review.

Mergeability is read before it counts against a PR. GitHub computes it lazily,
so a single read right after a push returns `null`; the guard re-reads a null
`mergeable` up to four times, five seconds apart, inside the same sweep. A PR
still null after that keeps the one-cycle bound it had before, and a conflict
(`mergeable=false`) is reported at once. One null read used to be enough to fail
a run over a PR that was never conflicted (#1312).

The data-only allowlist covers what the refresh itself writes: the generated
pages (`docs/about.html`, `accessibility.html`, `email.html`, `rows.html`,
`feed.xml`, `open.json`, `og.png`, `plan-points.json`, and the same four pages
for every non-default locale), the status-count badges (`status_conditions`,
`status_deposit`, `status_review`, `status_decision`, `status_inproc`,
`status_approved`, the `status_other` fallback and their `_<n>` variants, plus
`plans` and `updated`),
`docs/reviews/` previews and talking points, `plans/<plan>/plan.json`,
`out/` and `snapshots/latest.json`, plus the generated JSON already listed.
Anything else still stops the merge. The allowlist was swept against every
path `ginot/refresh.py` and `ginot/page.py` can write: everything whose content
depends on the data is on it. The constant paths (`sources.html` and
`style.css`, written from code constants) and the `shutil.copytree` of
`src/ginot/static` into `docs/` (scripts, stylesheets, vendor bundles, schemas,
the published field list) stay off it on purpose: they only change with a code
change, and a data refresh must never be able to ship unreviewed code.
`tests/test_data_pr_automerge.py` pins both halves of that split. JSON list bounds keep a 0.5x-3x ratio for
lists of ten or more; a shorter rolling window such as
`docs/api/v1/changes.json` may grow by at most ten entries instead, because a
ratio means nothing at that size (1 -> 4 after the 2026-12-15 to 2026-12-29
gap), while shrinking still has to stay above half - a non-empty list may not
empty out.

The one list that may shrink past that floor is the active-publications
baseline (`data/publications_active.json` and its `docs/` copy). A tik that
never resolved keeps its row, and the day the resolver places it outside the
council polygon the row leaves (issue #527), so one run can drop most of the
file: 126 to 10 on 2026-12-29, which the floor refused and a hand merge
resolved. The producer now records every row it dropped for that reason under
`dropped_out_of_polygon` in `data/publications_new_latest.json`, and the guard
allows the shrink only when each removed row was unresolved in the base and is
listed there. A row that vanishes from the source, and a row that was already
in scope, are not explained, and the shrink stays refused. The published
projection carries no `myIndex`, so rows are matched on `tik_num` there.

After the merge is confirmed, verify the deployed site's data and dates.
Once the owner flips the Pages source to GitHub Actions and sets the
PAGES_ACTIONS_DEPLOY repo variable (both owner decisions, #959), the
pages.yml workflow deploys on every merge to main: it re-renders the site
from the committed inputs and draws the og preview PNGs at deploy time
(check_docs_fresh.py --write --write-images). Until then, branch deploys keep
serving the committed docs/ as before, and a maintainer may request a build
after verifying the merged commit on main. The committed og PNGs stay in git
until a follow-up removes them, which first needs an answer for the
Cloudflare mirror and Vercel (they serve committed docs/ without a build).
The fetch workflow no longer requests builds or advances the Cloudflare mirror.
Do not force-push the mirror, from a still-running fetch job or anywhere else.
The `Promote Cloudflare mirror` workflow advances the mirror automatically once CI
finishes green on a main commit, fast-forward only. A manual continuation (the
workflow's `workflow_dispatch`) must use the confirmed main commit and
check current mirror state first; deploy and verify it separately. While CI is red
or the promotion has not run, the mirror may lag main. No callback or PR body text authorizes a scan, deployment,
or successor workflow.

### Cloudflare production branch: keep `mirror`

The existing Cloudflare Pages project `ginot-hair-plans` serves
`https://ginot-hair-plans.pages.dev/` from **`mirror`**, not `main`, using
`docs/` as the asset output directory and no build command. Preview deployments
are disabled. A merge to `main` updates this mirror once the
`Promote Cloudflare mirror` workflow fast-forwards the branch after green CI.

**Never delete `mirror` during branch cleanup**, even when its tip is fully
merged into `main` and it has no open PR. It is a deployment target, not a
finished feature branch. GitHub Pages environment pins do not list this external
Cloudflare dependency. See the [branch-cleanup checklist](branch-cleanup.md).

Before a manual mirror continuation, verify the current production branch
in Cloudflare and the current Git ref, then use the confirmed main
commit. If `mirror` is missing or the deployment configuration differs, stop
and report it before recreating a ref or changing settings. After deployment,
verify the production URL, source commit, data date and counts separately from
the primary site.

Audit-result still stages reviewed PRs; mavat-watch and mirror-ingest stage
data PRs for the guarded automerge.
Permit-feed successor routing remains fail-closed pending #565.

## Publication deadlines and the parcel fallback (#1310)

The active-publications baseline is built from the municipal publications page,
which records an objection-end date (`PD900`) for only some rows: for most, the
column is empty. The permit feed for the same case carries `publication_start`
and `publication_end_planned`, and the watch copies the end date into
`objection_deadline` when the page states none, stamping
`objection_deadline_source = "permit_feed_publication_end"`. A date the page
states is never overwritten. A window that ends before the row was published is
refused: it belongs to an earlier round of the same case (1984/0071.06 carries a
2023 end while its publication is in 2026). The comparison uses the row's own
publication date, or the feed's start when the page has none; with no anchor at
all nothing is filled. (1971/0766.04: published 2026-12-13, ends 2027-01-19.)

Placement has the same problem. A publication's case number is often missing
from the permit feed, which used to leave an in-area publication unresolved.
After the curated point evidence has run - and never overruling it - the
resolver falls back to the parcel the row itself declares ("גוש 30024 חלקה 47"
in its place description), then to the parcel the feed holds for the same
street and house number. An address match counts only when the entries whose
neighborhood suffix agrees with the row's own label agree on one parcel; an
ambiguous address is left unresolved rather than guessed. Both paths stamp
`in_polygon_source` (`declared_parcel`, `address_parcel_fallback`).

## One pending data PR at a time (#564)

weekly-refresh, mavat-watch (check mode), mirror-ingest and permit-feed start with a
read-only `pending` job. It runs `scripts/ci/pending_data_pr.py` with the
branch prefix that the workflow pushes (`weekly-refresh/`, `mavat-check/`,
`mirror-ingest/`, `permit-feed/`). The data job runs only after a `pending=false` verdict, so no
fetch, VPN or tunnel starts and no second PR is stacked while one still waits
to merge.

- **A PR is still open:** the run ends green with a `::notice::` that gives
  only its PR numbers. Review and merge, or close, that PR. Do not cancel it
  just to let a new fetch run.
- **A pending PR goes stale:** weekly-refresh passes `--max-age-hours 30`, so
  a pending PR older than 30 hours fails the run red instead of skipping green.
  The guard runs before each weekly fetch, so a PR still open at the next
  scheduled run has already blocked a full cycle, and that run is the one that
  goes red, naming the PRs and their ages. Nothing is fetched on that path, so
  a red run cannot stack a second PR.
- **The published stamp is checked:** when the refresh job was skipped and
  `WEEKLY_REFRESH_ENABLED` is not `false`, the summary job runs
  `scripts/ci/check_site_freshness.py --path docs/data.json --max-age-days 8`
  and fails the run if the site's own `generated` date is older than a cycle
  plus a day of slack. This is the backstop for a refresh that was disabled or
  a scheduled run that never fired. This is the check that would have caught
  the 2026-12-15 to 2026-12-28 freeze: PR #1241 sat open, every scheduled run
  reported success, and `docs/data.json` stayed stamped 2026-12-15.
- **The guard can't decide:** the run is red and fetches nothing (fail
  closed). This covers any API error, a malformed page, or more than 5,000
  open PRs.
- **Which PRs count:** all pages are read. Only same-repository heads count.
  Fork PRs and PRs from deleted forks are ignored.

Mavat discover mode never stages a PR, so it is exempt.
`tests/test_no_review_bypass.py` scans every workflow and CI script for merge,
approval, dispatch, re-run, Pages and default-branch or mirror push forms. Its
allowlist names each remaining exception with a reason.
