#!/usr/bin/env python3
"""Fail when the published site's data stamp is older than one refresh cycle.

The weekly refresh can end without refreshing: while a previous data PR still
awaits merge, the workflow skips the refresh job and the run reports success
(#564 guard). On 2026-12-15 a weekly-refresh PR opened and never merged; the
16.12 and 22.12 runs both skipped green and docs/data.json stayed stamped
2026-12-15 while the site looked current to the workflow and stale to the
reader. This check reads the stamp the site itself shows and fails the run
when it is older than the allowed age, so a skipped or no-op refresh cannot
pass as success.

Usage: check_site_freshness.py [--path docs/data.json] [--max-age-days 8]
       [--today YYYY-MM-DD]

Fails closed: a missing file, a missing or malformed stamp, or a stamp in the
future all exit 1.
"""

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

STAMP_FIELD = "generated"


def stamp_age_days(path: Path, today: dt.date) -> int:
    """Days between the site's data stamp and today. Raises ValueError."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError(f"{path} is not a JSON object")
    raw = data.get(STAMP_FIELD)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{path} has no {STAMP_FIELD} stamp")
    try:
        stamped = dt.date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ValueError(
            f"{path} has an unreadable {STAMP_FIELD} stamp: {raw!r}"
        ) from exc
    age = (today - stamped).days
    if age < 0:
        raise ValueError(f"{path} is stamped in the future: {raw}")
    return age


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--path", default="docs/data.json")
    ap.add_argument("--max-age-days", type=int, default=8)
    ap.add_argument("--today", default=None, help="override today (YYYY-MM-DD)")
    args = ap.parse_args(argv)
    today = (
        dt.date.fromisoformat(args.today)
        if args.today
        else dt.datetime.now(dt.timezone.utc).date()
    )
    try:
        age = stamp_age_days(Path(args.path), today)
    except (TypeError, ValueError) as exc:
        print(f"::error::site freshness unknown: {exc}", file=sys.stderr)
        return 1
    if age > args.max_age_days:
        print(
            f"::error::the published site's data stamp is {age} days old "
            f"(limit {args.max_age_days}); the weekly refresh did not land. "
            "A skipped or no-op refresh must not report success.",
            file=sys.stderr,
        )
        return 1
    print(f"site data stamp is {age} day(s) old (limit {args.max_age_days})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
