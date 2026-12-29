"""Snapshot diff: which plans are new / removed / changed status since last run."""

import datetime as dt

# The site's recent-changes panel is the only record of what moved. A run that
# finds nothing new must carry the previous events forward instead of erasing
# them: until 2026-12-29 each run wrote its own diff alone, so the scheduled
# run three minutes after a merge emptied the four changes that had just been
# published. Owner decision 2026-12-29: keep a 30-day history.
HISTORY_DAYS = 30


def diff_snapshots(old_rows: list[dict], new_rows: list[dict]) -> list[dict]:
    old = {r["pl_number"]: r for r in old_rows}
    new = {r["pl_number"]: r for r in new_rows}
    events = []
    for num, r in new.items():
        if num not in old:
            events.append(
                {
                    "kind": "new",
                    "pl_number": num,
                    "pl_name": r["pl_name"],
                    "station_desc": r["station_desc"],
                    "mavat_url": r["mavat_url"],
                }
            )
        elif old[num]["station_desc"] != r["station_desc"]:
            events.append(
                {
                    "kind": "status_change",
                    "pl_number": num,
                    "pl_name": r["pl_name"],
                    "from": old[num]["station_desc"],
                    "to": r["station_desc"],
                    "mavat_url": r["mavat_url"],
                }
            )
    for num, r in old.items():
        if num not in new:
            events.append(
                {
                    "kind": "removed",
                    "pl_number": num,
                    "pl_name": r["pl_name"],
                    "station_desc": r["station_desc"],
                    "mavat_url": r["mavat_url"],
                }
            )
    return events


def merge_history(
    previous: list[dict], fresh: list[dict], today: str, days: int = HISTORY_DAYS
) -> list[dict]:
    """Recent change events, oldest kept, stamped with the date first seen.

    ``previous`` is the published feed from the last run (it may be empty or
    malformed, in which case those entries are skipped), ``fresh`` is this
    run's diff. Events keep the date they first carried; anything older than
    ``days`` drops out. Order is newest first, then by plan number.
    """
    cutoff = dt.date.fromisoformat(today) - dt.timedelta(days=days)
    merged: list[dict] = []
    seen: set[tuple] = set()
    for event in [*fresh, *previous]:
        if not isinstance(event, dict):
            continue
        stamped = dict(event)
        stamped["date"] = stamped.get("date") or today
        try:
            when = dt.date.fromisoformat(str(stamped["date"]))
        except ValueError:
            continue
        if when < cutoff:
            continue
        key = (
            stamped.get("kind"),
            stamped.get("pl_number"),
            stamped.get("from"),
            stamped.get("to"),
            stamped["date"],
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(stamped)
    merged.sort(
        key=lambda event: (str(event.get("date")), str(event.get("pl_number"))),
        reverse=True,
    )
    return merged


def read_published_changes(path) -> list[dict]:
    """The previous run's published feed, or an empty list when unusable.

    Fail-soft on purpose: a missing, unreadable or malformed feed must not stop
    a refresh, it only means there is no history to carry forward yet.
    """
    import json
    import os

    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            loaded = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(loaded, list):
        return []
    return [row for row in loaded if isinstance(row, dict)]
