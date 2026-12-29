#!/usr/bin/env python3
"""Report whether a same-repo data PR with a given branch prefix awaits merge.

Usage: pending_data_pr.py --repo OWNER/NAME --prefix weekly-refresh/ [--base BRANCH]

Scheduled data workflows call this before any network fetch, VPN or tunnel so a
run never stacks a second data PR while one is still waiting to
merge (refs #564).

Rules:
- Lists open PRs page by page (``per_page=100&page=N``) until a short page.
  Draft PRs are open PRs, so they count as pending too.
- By default PRs targeting ANY base branch count: a data PR opened against a
  non-default branch is still unmerged data. ``--base`` narrows the check to
  one base branch only when a caller explicitly wants that.
- Counts only PRs whose head is in this same repository and whose head ref
  starts with the prefix. The repository comparison ignores case, as GitHub
  owner and repository names do. Fork PRs, and PRs from deleted forks
  (``head.repo: null``), never count: these workflows only push same-repo
  branches.
- Fails closed: a missing, failing or stalled (``GH_TIMEOUT_SECONDS``) ``gh``, non-JSON or non-list page,
  malformed entry (including a ``head`` with no ``repo`` key, a ``head.repo``
  without a string ``full_name``, a non-string ``ref`` or a non-integer or
  boolean ``number``, checked even when ``head.repo`` is ``null``), or more
  than ``MAX_PAGES`` pages exits 1 without a verdict.

Callers need ``GH_TOKEN`` with ``pull-requests: read`` (wired separately from
this helper).

Output: ``pending=true|false`` and ``pending_prs=<numbers>`` on stdout and, when
set, appended to ``$GITHUB_OUTPUT``. Exit 0 whenever a verdict was reached.
Only PR numbers are printed, never titles, bodies or branch names.
"""

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.parse

PER_PAGE = 100
MAX_PAGES = 50
GH_TIMEOUT_SECONDS = 60


class GuardError(Exception):
    """The pending state could not be established; callers must fail closed."""


def _gh_page(repo, base, page):
    params = {"state": "open"}
    if base:
        params["base"] = base
    params.update(per_page=PER_PAGE, page=page)
    path = f"repos/{repo}/pulls?{urllib.parse.urlencode(params)}"
    try:
        r = subprocess.run(
            ["gh", "api", path],
            capture_output=True,
            text=True,
            check=False,
            timeout=GH_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise GuardError(f"gh api timed out on page {page}") from exc
    except OSError as exc:
        raise GuardError(f"gh could not be started on page {page}") from exc
    if r.returncode != 0:
        raise GuardError(f"gh api failed on page {page} (exit {r.returncode})")
    return r.stdout


def pending_prs_detailed(repo, prefix, base=None, fetch=_gh_page):
    """Return (number, created_at) for same-repo open PRs with the prefix."""
    if not prefix:
        raise GuardError("empty branch prefix")
    found = []
    for page in range(1, MAX_PAGES + 1):
        raw = fetch(repo, base, page)
        try:
            items = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise GuardError(f"page {page} is not JSON") from exc
        if not isinstance(items, list):
            raise GuardError(f"page {page} is not a list")
        for pr in items:
            if not isinstance(pr, dict) or not isinstance(pr.get("head"), dict):
                raise GuardError(f"malformed PR entry on page {page}")
            head = pr["head"]
            ref = head.get("ref")
            number = pr.get("number")
            # Validate every entry, a deleted fork included, before any skip.
            if (
                not isinstance(ref, str)
                or isinstance(number, bool)
                or not isinstance(number, int)
            ):
                raise GuardError(f"malformed PR entry on page {page}")
            if "repo" not in head:
                raise GuardError(f"malformed head.repo on page {page}")
            head_repo = head["repo"]
            if head_repo is None:
                continue  # deleted fork: cannot be one of our branches
            if not isinstance(head_repo, dict):
                raise GuardError(f"malformed head.repo on page {page}")
            full_name = head_repo.get("full_name")
            if not isinstance(full_name, str):
                raise GuardError(f"malformed PR entry on page {page}")
            if full_name.lower() == repo.lower() and ref.startswith(prefix):
                created = pr.get("created_at")
                found.append((number, created if isinstance(created, str) else None))
        if len(items) < PER_PAGE:
            return sorted(found)
    raise GuardError(f"more than {MAX_PAGES} pages of open PRs")


def pending_prs(repo, prefix, base=None, fetch=_gh_page):
    """Return sorted numbers of same-repo open PRs whose head ref has prefix."""
    return sorted(
        number for number, _ in pending_prs_detailed(repo, prefix, base, fetch)
    )


def stale_pending(detailed, max_age_hours, now):
    """Pending PRs that have waited longer than the allowed age.

    A pending PR blocks the next refresh by design (#564), but it must not do
    so silently forever: while one sits unmerged the weekly run skips green and
    the site goes stale with no red check (2026-12-15 to 2026-12-28).
    """
    stale = []
    for number, created in detailed:
        if not isinstance(created, str) or not created:
            raise GuardError(f"PR #{number} has no created_at")
        try:
            opened = dt.datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError as exc:
            raise GuardError(f"PR #{number} has an unreadable created_at") from exc
        if opened.tzinfo is None:
            opened = opened.replace(tzinfo=dt.timezone.utc)
        age = (now - opened).total_seconds() / 3600
        if age > max_age_hours:
            stale.append((number, round(age, 1)))
    return stale


def main(argv=None, fetch=_gh_page, now=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--base", default=None)
    ap.add_argument(
        "--max-age-hours",
        type=float,
        default=None,
        help="fail when a pending PR has awaited merge longer than this",
    )
    args = ap.parse_args(argv)
    try:
        detailed = pending_prs_detailed(args.repo, args.prefix, args.base, fetch=fetch)
        prs = sorted(number for number, _ in detailed)
        if args.max_age_hours is not None and detailed:
            moment = now or dt.datetime.now(dt.timezone.utc)
            stale = stale_pending(detailed, args.max_age_hours, moment)
            if stale:
                listed = ", ".join(f"#{n} ({h}h)" for n, h in stale)
                print(
                    f"::error::pending data PR(s) {listed} have awaited merge longer "
                    f"than {args.max_age_hours}h; the refresh cannot run and the site "
                    "is going stale",
                    file=sys.stderr,
                )
                return 1
    except GuardError as exc:
        print(f"::error::pending-PR guard failed closed: {exc}", file=sys.stderr)
        return 1
    lines = [
        f"pending={'true' if prs else 'false'}",
        "pending_prs=" + " ".join(str(n) for n in prs),
    ]
    print("\n".join(lines))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
