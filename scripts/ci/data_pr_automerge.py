#!/usr/bin/env python3
"""Guarded auto-merge for automated data PRs (issue #1037).

Scans open same-repo PRs from the four automated data producers
(permit-feed/, weekly-refresh/, mirror-ingest/, publications/ branch
prefixes) and merges without squashing at most ``--max-merges`` of them - only when
every gate passes:

1. Provenance: same-repo head with a producer branch prefix, authored by
   the repo owner (the automation account), not a draft, no
   ``no-automerge`` label.
2. Data-only paths: every changed file is ``data/*.json`` that already
   exists on the base branch, or one of the exact generated-site paths the
   producers stage. No deletions, renames, new data files, code, workflows
   or hand-written docs.
3. JSON sanity: every changed JSON parses on both sides, keeps its
   top-level type, keeps the exact dict key set, and stays within
   [0.5x, 3x] of the base list length.
4. Secrets/PII scan: every added diff line is free of token patterns,
   private-key headers, password assignments, email addresses,
   checksum-valid Israeli ID numbers and Israeli phone numbers.
5. Green CI at the exact head sha (all check runs completed
   success/neutral/skipped), PR mergeable, no CHANGES_REQUESTED review at
   the head.
6. Non-squash merge via the API bound to the validated head sha - a moved head
   makes GitHub reject the call.

Fail-closed: any API error, unexpected shape or failed check skips the PR
for the normal manual review path. Nothing is force-pushed or closed.

Audit comment posts from the script; the merge itself is a gated
workflow step in data-automerge.yml (allowlisted in
tests/test_no_review_bypass.py) so no ci script can merge on its own.

Usage: data_pr_automerge.py --repo OWNER/NAME [--max-merges N] [--dry-run]
Env: GH_TOKEN with contents+pull-requests write (the refresh PAT).
Writes merge_pr/merge_sha/merge_title to $GITHUB_OUTPUT for the merge
step when the first eligible PR is found.

Exit 0 with a per-PR report. Exit 1 when the sweep itself fails, and also
when nothing merged and at least one candidate is blocked by something a
scheduled run will not clear - a conflict, a changes-requested review, a
failed check, a path outside the allowlist, or a wait that has outlived one
scheduling cycle. That second exit is the loud failure: an automated data PR
must never sit at "0 eligible" indefinitely without the job going red.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from collections.abc import Callable
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ginot import i18n

GH_TIMEOUT_SECONDS = 60
# GitHub computes a PR's mergeability lazily, so a read right after a push or a
# base update returns null. Poll it a few times inside the sweep before calling
# the PR stuck: five reads fifteen seconds apart is longer than GitHub usually
# needs and short enough that one candidate still fits the job budget (#1312).
MERGEABLE_POLL_ATTEMPTS = 4
MERGEABLE_POLL_SECONDS = 5.0
MAX_PAGES = 10
MERGE_CONCLUSIONS = {"success", "neutral", "skipped"}
PRODUCER_PREFIXES = (
    "permit-feed/",
    "weekly-refresh/",
    "mirror-ingest/",
    "publications/",
    "mavat-check/",
)
OPT_OUT_LABEL = "no-automerge"

_LOCALE_PAGES = tuple(
    f"docs/{lang}/{page}"
    for lang in i18n.lang_codes()
    if lang != i18n.default_lang()
    for page in ("index.html", "permits.html", "permits-default.html")
)
ALLOWED_DOCS_EXACT = frozenset(
    {
        "docs/index.json",
        "docs/index.html",
        "docs/data.json",
        "docs/permit-ids.json",
        "docs/permit-points.json",
        "docs/permits.html",
        "docs/permits-default.html",
        "docs/publications_active.json",
        # #121 versioned API outputs, staged by permit-feed publication
        # commits (#1065); same generated-data class as the pages above.
        "docs/api/v1/plans.json",
        "docs/api/v1/permits.json",
        "docs/api/v1/changes.json",
        "docs/api/v1/meta.json",
    }
    | set(_LOCALE_PAGES)
)
# Pages and files the weekly refresh regenerates from committed inputs. They
# are the same rendered data class as docs/index.html, but the refresh cannot
# merge itself without them: on 2026-12-29 the guard refused #1295 on 73 such
# paths, which is why every weekly refresh PR has needed a hand merge.
ALLOWED_DOCS_PAGES = frozenset(
    {
        "docs/about.html",
        "docs/accessibility.html",
        "docs/email.html",
        "docs/rows.html",
        "docs/feed.xml",
        "docs/open.json",
        "docs/og.png",
        "docs/plan-points.json",
        "docs/badge/updated.json",
        # The plan-count badge ginot/refresh.py writes every run; its message is
        # the plan count, so it changes whenever the data does.
        "docs/badge/plans.json",
    }
    | {
        f"docs/{lang}/{page}"
        for lang in i18n.lang_codes()
        if lang != i18n.default_lang()
        for page in ("about.html", "accessibility.html", "email.html", "rows.html")
    }
)
ALLOWED_OUTPUT_EXACT = frozenset(
    {
        "out/changes.json",
        "out/ginot_hair_plans.csv",
        "out/ginot_hair_plans.xlsx",
        "snapshots/latest.json",
    }
)
REVIEW_IMAGE_RE = re.compile(r"docs/reviews/og_101-\d{7}\.png\Z")
REVIEW_POINTS_RE = re.compile(r"docs/reviews/talking_points_101-\d{7}\.html\Z")
PLAN_JSON_RE = re.compile(r"plans/101-\d{7}/plan\.json\Z")
# The status-count badges ginot/refresh.py writes: one slug per status family
# plus the status_other fallback, and a _<n> suffix when two statuses share a
# slug. Nothing else under docs/badge/status_ is a refresh output.
STATUS_BADGE_RE = re.compile(
    r"docs/badge/status_(?:conditions|deposit|review|decision|inproc|approved|other)"
    r"(?:_\d{1,3})?\.json\Z"
)

BADGE_RE = re.compile(r"docs/badge/parcel-[A-Za-z0-9._-]+\.json\Z")
DATA_JSON_RE = re.compile(r"data/[A-Za-z0-9._-]+\.json\Z")

SECRET_RES = tuple(
    re.compile(pattern, flags)
    for pattern, flags in (
        (r"ghp_[A-Za-z0-9]{20,}", 0),
        (r"github_pat_[A-Za-z0-9_]{20,}", 0),
        (r"gh[ousr]_[A-Za-z0-9]{20,}", 0),
        (r"sk-[A-Za-z0-9]{20,}", 0),
        (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", 0),
        (r"[\"']?password[\"']?\s*[:=]", re.IGNORECASE),
        (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", 0),
        (r"\b0\d{1,2}-?\d{7}\b", 0),
    )
)
IL_ID_RE = re.compile(r"\b\d{9}\b")
LIST_SHRINK_FLOOR = 0.5
LIST_GROWTH_CEILING = 3.0
# Below this length a ratio bound is meaningless: docs/api/v1/changes.json is a
# rolling window that held 1 entry before a two-week gap produced 4, which the
# 3x ceiling read as a 4x jump. Short lists get an absolute bound instead.
LIST_RATIO_FLOOR = 10
LIST_ABSOLUTE_SLACK = 10
# The publications baseline is the one data list that legitimately shrinks a
# lot: a tik that never resolved keeps its row, and the day the resolver places
# it outside the council polygon the row leaves (#527). The producer records
# exactly those rows in the alert payload it writes in the same PR, so the
# guard can require the explanation instead of reading a large drop as a bad
# scrape (2026-12-29: 126 -> 10 blocked the sweep and needed a hand merge).
PUBLICATIONS_ACTIVE_PATHS = frozenset(
    {"data/publications_active.json", "docs/publications_active.json"}
)
PUBLICATIONS_ALERT_PATH = "data/publications_new_latest.json"
# The alert payload is a dict whose key set is part of its contract, so the one
# key the producer added for the explanation above may be added to it; no other
# key may appear or disappear, and the added key is the only allowance.
PUBLICATIONS_ALERT_NEW_KEYS = frozenset({"dropped_out_of_polygon"})


def gh_api(path: str, method: str = "GET", payload: dict | None = None) -> object:
    """One gh api call, fail-closed: errors raise RuntimeError."""
    command = ["gh", "api", "--method", method, path]
    if payload is not None:
        command += ["--input", "-"]
    result = subprocess.run(
        command,
        input=json.dumps(payload) if payload is not None else None,
        capture_output=True,
        text=True,
        timeout=GH_TIMEOUT_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"gh api {path} failed: {result.stderr.strip()[:200]}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"gh api {path} returned non-JSON") from error


def file_text_at_ref(repo: str, filename: str, ref: str) -> str:
    """Decoded file text at a ref.

    The contents API omits `content` for files over 1MB (e.g.
    data/permit_mirror.json); fall back to the git blob API, which serves
    the same bytes for blobs up to 100MB. Fail closed when neither path
    yields text.
    """
    import base64

    root = f"repos/{repo}/contents/{urllib.parse.quote(filename)}"
    payload = gh_api(f"{root}?ref={urllib.parse.quote(ref)}")
    content = payload.get("content") if isinstance(payload, dict) else None
    if content:
        return base64.b64decode(content).decode("utf-8")
    sha = payload.get("sha") if isinstance(payload, dict) else None
    if not sha:
        raise RuntimeError(f"no content or blob sha for {filename}@{ref}")
    blob = gh_api(f"repos/{repo}/git/blobs/{sha}")
    blob_content = blob.get("content") if isinstance(blob, dict) else None
    if not blob_content:
        raise RuntimeError(f"empty blob for {filename}@{ref}")
    return base64.b64decode(blob_content).decode("utf-8")


def gh_api_paginated(path: str) -> list:
    """Paginate a list endpoint, fail-closed on shape errors or overflow."""
    separator = "&" if "?" in path else "?"
    items: list = []
    for page in range(1, MAX_PAGES + 1):
        chunk = gh_api(f"{path}{separator}per_page=100&page={page}")
        if not isinstance(chunk, list):
            raise TypeError(f"gh api {path} page {page} was not a list")
        items.extend(chunk)
        if len(chunk) < 100:
            return items
    raise RuntimeError(f"gh api {path} exceeded {MAX_PAGES} pages")


def path_allowed(filename: str, status: str, base_files: set[str]) -> str | None:
    """None when the path is inside the data-only allowlist, else a reason."""
    if status != "modified" and not (status == "added" and BADGE_RE.match(filename)):
        return f"status {status!r} is not allowed for {filename}"
    if filename in ALLOWED_DOCS_EXACT or filename in ALLOWED_DOCS_PAGES:
        return None
    if filename in ALLOWED_OUTPUT_EXACT:
        return None
    if (
        BADGE_RE.match(filename)
        or STATUS_BADGE_RE.match(filename)
        or REVIEW_IMAGE_RE.match(filename)
        or REVIEW_POINTS_RE.match(filename)
        or PLAN_JSON_RE.match(filename)
    ):
        return None
    if DATA_JSON_RE.match(filename):
        if filename in base_files:
            return None
        return f"new data file {filename} is not allowed"
    return f"path {filename} is outside the data-only allowlist"


def _row_identity(row: dict) -> tuple[str, object]:
    """A baseline row's stable identity: myIndex when present, else tik_num.

    The published projection keeps only PUBLIC_FIELDS and carries no myIndex,
    so the two copies of the baseline are matched on whichever identifier the
    file actually holds.
    """
    if row.get("myIndex") is not None:
        return ("myIndex", row["myIndex"])
    return ("tik_num", row.get("tik_num"))


def publications_shrink_unexplained(
    base: list, head: list, alert_text: str | None
) -> str | None:
    """None when every removed row is an unresolved tik resolved out of scope.

    Every row the head drops must have been unresolved (``in_polygon`` null)
    in the base, and the producer's alert payload in the same PR must list its
    myIndex under ``dropped_out_of_polygon``. Anything else is unexplained.
    """
    if alert_text is None:
        return "no alert payload in the PR to explain the drop"
    try:
        alert = json.loads(alert_text)
    except json.JSONDecodeError:
        return "alert payload no longer parses as JSON"
    if not isinstance(alert, dict):
        return "alert payload is not an object"
    dropped = alert.get("dropped_out_of_polygon")
    if not isinstance(dropped, list):
        return "alert payload has no dropped_out_of_polygon list"
    explained: set[tuple[str, object]] = set()
    for row in dropped:
        if not isinstance(row, dict) or row.get("in_polygon") is not False:
            continue
        explained.add(_row_identity(row))
        if row.get("myIndex") is not None:
            # The projection matches on tik_num, so a recorded row explains its
            # published counterpart as well.
            explained.add(("tik_num", row.get("tik_num")))
    kept = {_row_identity(row) for row in head if isinstance(row, dict)}
    removed = [
        row for row in base if isinstance(row, dict) and _row_identity(row) not in kept
    ]
    if not removed:
        return "no baseline row was removed, so resolution explains nothing"
    settled = [row for row in removed if row.get("in_polygon") is not None]
    if settled:
        return (
            f"{len(settled)} removed row(s) were already resolved, so "
            "resolution does not explain their removal"
        )
    missing = [row for row in removed if _row_identity(row) not in explained]
    if missing:
        return (
            f"{len(missing)} removed row(s) are not listed in the alert "
            "payload's dropped_out_of_polygon"
        )
    return None


def json_sane(
    path: str,
    base_text: str,
    head_text: str,
    explain: Callable[[list, list], str | None] | None = None,
    allow_added_keys: frozenset[str] | None = None,
) -> str | None:
    """None when the JSON change is structurally sane, else a reason.

    `explain` lets one named list justify a shrink: it receives the parsed
    base and head lists and returns None when the drop is explained.
    """
    try:
        base = json.loads(base_text)
        head = json.loads(head_text)
    except json.JSONDecodeError as error:
        return f"{path} no longer parses as JSON: {error}"
    if type(base) is not type(head):
        return f"{path} changed top-level type"
    if isinstance(base, dict):
        if set(base) != set(head):
            added = set(head) - set(base)
            dropped_keys = set(base) - set(head)
            if not (
                allow_added_keys
                and added
                and added <= allow_added_keys
                and not dropped_keys
            ):
                return f"{path} changed top-level keys"
    elif isinstance(base, list):
        reason = None
        if not base and head:
            reason = f"{path} list grew from empty"
        elif base:
            if len(base) < LIST_RATIO_FLOOR:
                # A ratio says nothing at size one, so growth is bounded
                # absolutely; shrinkage keeps the ratio floor, which also
                # refuses a non-empty list emptying out.
                if len(head) - len(base) > LIST_ABSOLUTE_SLACK:
                    reason = (
                        f"{path} list length {len(base)} -> {len(head)} grows "
                        f"more than {LIST_ABSOLUTE_SLACK} entries"
                    )
                elif len(head) < len(base) * LIST_SHRINK_FLOOR:
                    reason = (
                        f"{path} list length {len(base)} -> {len(head)} "
                        "shrinks below half"
                    )
            elif not (
                LIST_SHRINK_FLOOR <= len(head) / len(base) <= LIST_GROWTH_CEILING
            ):
                reason = f"{path} list length {len(base)} -> {len(head)} out of bounds"
        if reason and explain is not None and len(head) < len(base):
            unexplained = explain(base, head)
            if unexplained is None:
                return None
            return f"{reason}; {unexplained}"
        return reason
    return None


def il_id_valid(digits: str) -> bool:
    """Israeli ID checksum: even positions doubled, digit-summed, mod 10."""
    total = 0
    for index, char in enumerate(digits):
        value = int(char) * (2 if index % 2 else 1)
        total += value // 10 + value % 10
    return total % 10 == 0


def added_lines(base_text: str, head_text: str) -> list[str]:
    """Lines added between two file versions: the secrets/PII scan input for
    oversized diff entries, whose patch GitHub omits."""
    return [
        line[1:]
        for line in difflib.unified_diff(
            base_text.splitlines(), head_text.splitlines(), lineterm="", n=0
        )
        if line.startswith("+") and not line.startswith("+++")
    ]


def added_line_clean(line: str) -> str | None:
    """None when an added diff line is free of secrets/PII, else a reason."""
    for pattern in SECRET_RES:
        if pattern.search(line):
            return f"secret/PII pattern {pattern.pattern!r}"
    for match in IL_ID_RE.finditer(line):
        if il_id_valid(match.group()):
            return "checksum-valid Israeli ID number"
    return None


def pr_detail(repo: str, number: int) -> dict:
    """PR detail, re-read while GitHub has not computed mergeability yet.

    A single read turns the normal lazy-computation window into a stuck PR: on
    2026-12-30 a data PR read as ``mergeable=None`` on one cycle and the next
    cycle failed the sweep over it (#1312). Polling a bounded number of times
    lets the ordinary case resolve inside the same sweep, and a PR that is
    still null afterwards keeps the aged bound it had before.
    """
    detail = gh_api(f"repos/{repo}/pulls/{number}")
    for _ in range(MERGEABLE_POLL_ATTEMPTS - 1):
        if detail.get("mergeable") is not None:
            return detail
        time.sleep(MERGEABLE_POLL_SECONDS)
        detail = gh_api(f"repos/{repo}/pulls/{number}")
    return detail


def check_pr(repo: str, pr: dict, base_files: set[str]) -> list[str]:
    """Return the list of gate failures for one candidate PR (empty = ok)."""
    reasons: list[str] = []
    head = pr.get("head") or {}
    head_repo = head.get("repo") or {}
    if head_repo.get("full_name", "").lower() != repo.lower():
        return ["fork or cross-repo head"]
    if not str(head.get("ref", "")).startswith(PRODUCER_PREFIXES):
        return ["branch prefix is not a data producer"]
    if (pr.get("user") or {}).get("login", "").lower() != repo.split("/")[0].lower():
        return ["author is not the automation account"]
    if pr.get("draft"):
        return ["draft PR"]
    labels = {label.get("name") for label in pr.get("labels") or []}
    if OPT_OUT_LABEL in labels:
        return [f"{OPT_OUT_LABEL} label set"]
    number = pr["number"]
    head_sha = head.get("sha", "")

    detail = pr_detail(repo, number)
    if detail.get("mergeable") is not True:
        reasons.append(f"mergeable={detail.get('mergeable')}")
    reviews = gh_api_paginated(f"repos/{repo}/pulls/{number}/reviews")
    if any(
        review.get("state") == "CHANGES_REQUESTED"
        and review.get("commit_id") == head_sha
        for review in reviews
    ):
        reasons.append("CHANGES_REQUESTED review at head")

    files = gh_api_paginated(f"repos/{repo}/pulls/{number}/files")
    if not files:
        reasons.append("empty diff")
    for entry in files:
        filename = entry.get("filename", "")
        reason = path_allowed(filename, entry.get("status", ""), base_files)
        if reason:
            reasons.append(reason)
            continue
        # Oversized diff entries carry no patch: fetch both blobs once and
        # compute the added lines locally, so the secrets/PII scan still
        # runs (skipping the scan for big data files would silence it
        # exactly where it matters). Fetch/decode failures raise and the
        # per-PR catch skips this PR (fail closed).
        base_text = head_text = None
        patch = entry.get("patch")
        if patch is None or filename.endswith(".json"):
            base_text = file_text_at_ref(repo, filename, pr["base"]["ref"])
            head_text = file_text_at_ref(repo, filename, head_sha)
        added = (
            added_lines(base_text, head_text)
            if patch is None
            else [
                line[1:]
                for line in patch.splitlines()
                if line.startswith("+") and not line.startswith("+++")
            ]
        )
        for line in added:
            hit = added_line_clean(line)
            if hit:
                reasons.append(f"{filename}: {hit}")
        if filename.endswith(".json"):
            explain = None
            if filename in PUBLICATIONS_ACTIVE_PATHS:
                explain = partial(
                    publications_shrink_unexplained,
                    alert_text=file_text_at_ref(
                        repo, PUBLICATIONS_ALERT_PATH, head_sha
                    ),
                )
            sane = json_sane(
                filename,
                base_text,
                head_text,
                explain=explain,
                allow_added_keys=(
                    PUBLICATIONS_ALERT_NEW_KEYS
                    if filename == PUBLICATIONS_ALERT_PATH
                    else None
                ),
            )
            if sane:
                reasons.append(sane)

    runs = gh_api(f"repos/{repo}/commits/{head_sha}/check-runs?per_page=100")
    check_runs = runs.get("check_runs", []) if isinstance(runs, dict) else []
    if not check_runs:
        reasons.append("no check runs at head")
    elif len(check_runs) >= 100:
        reasons.append("check-run page overflow")
    else:
        for run in check_runs:
            if run.get("status") != "completed":
                reasons.append(f"check {run.get('name')} still {run.get('status')}")
            elif run.get("conclusion") not in MERGE_CONCLUSIONS:
                reasons.append(f"check {run.get('name')} = {run.get('conclusion')}")
    return reasons


# One scheduling cycle of data-automerge.yml (cron 7,27,47). A wait older than
# this is not "not yet" any more: nothing is coming to clear it, so it has to
# reach the fail block (#1269).
WAIT_CYCLE_MINUTES = 20


def check_still_running(reason: str) -> bool:
    """True for the skip reason that names a check at the head still running."""
    return reason.startswith("check ") and " still " in reason


def check_in_progress(reason: str) -> bool:
    """True for a check at the head that a runner is actively working on.

    `queued`, `waiting`, `pending` and `requested` all mean no runner has
    picked the job up; `in_progress` means one has, so it is evidence of
    progress rather than a stall (#1276).
    """
    return check_still_running(reason) and " still in_progress" in reason


def wait_reason(reason: str) -> bool:
    """True for the skip reasons a later run can clear on its own.

    A check that is still running, a head with no check runs yet and an
    unknown mergeable state are all "not yet". Everything else - conflicts, a
    changes-requested review at the head, a path outside the allowlist, an
    empty diff, a failed check, a guard error - needs a human or a new push.
    """
    return (
        check_still_running(reason)
        or reason == "no check runs at head"
        or reason == "mergeable=None"
    )


def self_resolving(reason: str, waited_minutes: int | None = None) -> bool:
    """True when a later run clears this skip on its own.

    A wait is self-resolving only while it is fresh. Past one scheduling cycle
    the same reason means nothing is going to produce the checks or resolve the
    mergeable state, and the PR would sit at "0 eligible" with exit 0 forever -
    the silent stall the fail block exists to remove (#1269).

    One exception, and it is a distinction rather than a relaxation: a check
    that a runner is actively working on (`in_progress`) is progress, and
    workflow_run re-evaluates the guard when it completes, so its age says
    nothing about whether the queue is stuck (#1276). A check that is still
    `queued`, `waiting` or `pending` has no runner and can sit there forever,
    so it keeps the bound. An unknown age is treated as fresh, so a missing
    timestamp never turns a healthy queue red.
    """
    if not wait_reason(reason):
        return False
    if check_in_progress(reason):
        return True
    if waited_minutes is None:
        return True
    return waited_minutes <= WAIT_CYCLE_MINUTES


def stuck_skips(
    skipped: dict[int, list[str]],
    merged: int,
    waited: dict[int, int] | None = None,
) -> dict[int, list[str]]:
    """Skipped PRs that a scheduled run will not clear, when nothing merged.

    A PR is waiting, not stuck, while any of its wait reasons is still fresh,
    and a check a runner is working on is a wait at any age because a later
    workflow_run clears it (#1276). Failing the sweep during an ordinary CI run
    would turn every data PR into a red auto-merge run. Past one cycle an
    unresolvable reason - no check runs at head, mergeable=None, a check that
    is still queued - is reported instead (#1269).
    """
    if merged:
        return {}
    waited = waited or {}
    stuck: dict[int, list[str]] = {}
    for number, reasons in skipped.items():
        if any(self_resolving(reason, waited.get(number)) for reason in reasons):
            continue
        stuck[number] = reasons
    return stuck


def head_age_minutes(repo: str, sha: str, now: datetime | None = None) -> int | None:
    """Minutes since the head commit was committed, or None when it has no date.

    A failed lookup raises rather than returning None. "The API would not tell
    me the age" and "this commit carries no usable timestamp" are different
    facts, and only the second one is safe to treat as fresh: a persistent
    lookup failure used to look exactly like a healthy queue (#1279).
    """
    commit = gh_api(f"repos/{repo}/commits/{sha}")
    try:
        stamp = commit["commit"]["committer"]["date"]
        committed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    # AttributeError covers a payload whose date is null or not a string:
    # .replace on a non-string raises before fromisoformat ever sees it, and
    # that must read as "no date", not abort the sweep (#1316).
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    now = now or datetime.now(timezone.utc)
    return int((now - committed).total_seconds() // 60)


def report_notes(
    unjudged: set[int],
    audit_failures: dict[int, str],
    merged: int,
) -> list[str]:
    """Lines the sweep prints when it could not judge or record a PR.

    Neither case changes the exit code. The stall block fails a run only for a
    reason a later run cannot clear; these two are reported instead, so the
    cycle is not silent while the run stays green (#1279).
    """
    notes: list[str] = []
    if unjudged:
        notes.append(
            "WARNING: head age unavailable for "
            + ", ".join(f"#{number}" for number in sorted(unjudged))
            + " - the stall block treated them as fresh for this run"
        )
    if audit_failures and merged:
        notes.append(
            "WARNING: the audit comment did not post for "
            + ", ".join(f"#{number}" for number in sorted(audit_failures))
            + f", and this run merged {merged} other PR(s), so it exits 0; "
            "the next scheduled run retries"
        )
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--max-merges", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not os.environ.get("GH_TOKEN"):
        print("FAIL: GH_TOKEN is required")
        return 1

    owner = args.repo.split("/")[0]
    base_ref = "main"
    try:
        pulls = [
            pr
            for pr in gh_api_paginated(f"repos/{args.repo}/pulls?state=open")
            if (pr.get("head") or {}).get("repo")
            and (pr["head"]["repo"].get("full_name", "").lower() == args.repo.lower())
            and str(pr["head"].get("ref", "")).startswith(PRODUCER_PREFIXES)
            and (pr.get("user") or {}).get("login", "").lower() == owner.lower()
        ]
        base_tree = gh_api(f"repos/{args.repo}/git/trees/{base_ref}?recursive=1")
        base_files = {
            entry["path"] for entry in base_tree.get("tree", []) if "path" in entry
        }
        if base_tree.get("truncated"):
            raise RuntimeError("base tree listing truncated")
    except (RuntimeError, KeyError) as error:
        print(f"FAIL: {error}")
        return 1

    merged = 0
    skipped: dict[int, list[str]] = {}
    waited: dict[int, int] = {}
    unjudged: set[int] = set()
    audit_failures: dict[int, str] = {}
    for pr in sorted(pulls, key=lambda item: item["number"]):
        number, head_sha = pr["number"], pr["head"]["sha"]
        try:
            reasons = check_pr(args.repo, pr, base_files)
        # ValueError covers base64/UTF-8 decode failures from the blob
        # fallback: one malformed file must skip its PR, never abort the
        # whole sweep (review follow-up, #1061).
        except (RuntimeError, KeyError, ValueError) as error:
            reasons = [f"guard error: {error}"]
        if reasons:
            skipped[number] = reasons
            if any(wait_reason(reason) for reason in reasons):
                try:
                    age = head_age_minutes(args.repo, head_sha)
                except RuntimeError as error:
                    age = None
                    unjudged.add(number)
                    print(
                        f"::error title=Data automerge::PR #{number}: head age "
                        f"unavailable ({error}); the stall block cannot judge it"
                    )
                if age is not None:
                    waited[number] = age
            print(f"PR #{number}: SKIP - " + "; ".join(reasons))
            continue
        if merged >= args.max_merges:
            print(f"PR #{number}: eligible, held by --max-merges={args.max_merges}")
            continue
        if args.dry_run:
            print(f"PR #{number}: eligible (dry run, not merged)")
            merged += 1
            continue
        summary = (
            "Auto-merge guard passed (refs #1037): data-only paths, JSON "
            "sanity, secrets/PII scan clean, CI green at "
            f"{head_sha}. The gated merge step in data-automerge.yml "
            "preserves the source commits with a non-squash merge bound to this sha."
        )
        try:
            gh_api(
                f"repos/{args.repo}/issues/{number}/comments",
                method="POST",
                payload={"body": summary},
            )
        except RuntimeError as error:
            # The guard passed but could not say so. Nothing merged and nothing
            # was recorded, so an empty skip map would exit 0 - the one case
            # where the failure is the guard's own (#1269).
            skipped[number] = [f"audit comment failed: {error}"]
            audit_failures[number] = str(error)
            print(
                f"::error title=Data automerge::PR #{number}: audit comment "
                f"failed ({error})"
            )
            continue
        output_path = os.environ.get("GITHUB_OUTPUT")
        if output_path:
            with open(output_path, "a", encoding="utf-8") as output:
                output.write(f"merge_pr={number}\n")
                output.write(f"merge_sha={head_sha}\n")
                output.write(f"merge_title={pr['title']} (#{number})\n")
        print(
            f"PR #{number}: eligible at {head_sha} (merge step gated on the kill switch)"
        )
        merged += 1
        if merged >= args.max_merges:
            break
    print(f"done: {merged} eligible, {len(pulls)} candidate(s)")
    for note in report_notes(unjudged, audit_failures, merged):
        print(note)
    stuck = stuck_skips(skipped, merged, waited)
    if stuck:
        print(
            "FAIL: nothing merged and at least one data PR is blocked by something "
            "a scheduled run will not clear:"
        )
        for number, reasons in sorted(stuck.items()):
            print(f"  PR #{number}: " + "; ".join(reasons))
        print(
            "Fix or close the PRs above. While they sit, the producer's next batch "
            "queues behind them and the site data stops refreshing."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
