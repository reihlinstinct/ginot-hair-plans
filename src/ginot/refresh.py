"""Weekly refresh: query iplan for plans in the Ginot HaIr council polygon,
build CSV/XLSX, diff against the previous snapshot, render the static site.

Usage:
  PYTHONPATH=src python -m ginot.refresh [--council data/council_ginot_hair.geojson] [--out out/] [--site site/]

The refresh is designed to run from any free scheduler (see README): it is a
plain script with no GitHub Actions dependency.
"""

import datetime
import json
import os
import sys

from shapely.geometry import shape

from ginot import diff, iplan, outputs, page, tracking
from ginot.cli_spec import parser_for
from ginot.dates import today_il


def load_council(path):
    with open(path, encoding="utf-8") as fh:
        gj = json.load(fh)
    # committed GeoJSON is WGS84; project back to EPSG:2039 for the query
    import shapely
    from pyproj import Transformer

    t = Transformer.from_crs("EPSG:4326", "EPSG:2039", always_xy=True)
    return shapely.transform(shape(gj["geometry"]), t.transform, interleaved=False)


def _apply_deadline_override(r, info, ov):
    """Re-evaluate one row's verified-deadline override from scratch.

    Always resets both fields first: staleness is re-evaluated on every
    merge, so a stale override must not survive on an already-enriched
    (e.g. snapshot) row. The override verifies the window computed from ONE
    specific publication (its publication_date): a missing/invalid anchor
    rejects it, and a later source publication recomputes the derived dates
    and makes it stale, so it stops winning instead of pinning a superseded
    deadline. Empty strings keep the outputs row schema intact.
    """
    r["objection_deadline_verified"] = ""
    r["objection_deadline_verified_source"] = ""
    if not (ov and ov.get("deadline")):
        return
    anchor = ov.get("publication_date")
    try:
        datetime.date.fromisoformat(anchor)
    except (TypeError, ValueError):
        return
    # Only PUBLICATIONS can supersede the verified window: the iplan
    # advertise date always counts, but the land status date counts only
    # when it is a deposit publication - a later non-deposit land status
    # (committee decision, approval, ...) does not restart the clock.
    pubs = [r.get("pl_date_advertise")]
    if (info or {}).get("is_deposit_publication"):
        pubs.append((info or {}).get("land_status_date"))
    pubs = [d for d in pubs if d]
    if pubs and max(pubs) > anchor:
        return
    r["objection_deadline_verified"] = ov["deadline"]
    r["objection_deadline_verified_source"] = ov.get("source", "")


from .forum_claims import merge_forum_deadline_claims


def merge_land_status(
    rows,
    land_path="data/land_plan_status.json",
    overrides_path="data/deadline_overrides.json",
):
    """Merge land.gov.il (TabaSearch) deposit-publication status into rows.

    The statutory objection clock runs from the LATEST deposit-notice
    publication (Planning and Building Law s.102), so when the land feed
    reports a deposit-publication status with a status date, the derived
    deadlines are recomputed from max(iplan publication, land status date):
    +60d (legacy display) and +2 calendar months (statutory s.102 window).

    data/deadline_overrides.json holds per-plan VERIFIED deadlines, read
    from the plan's actual signed deposit notice when the generic
    derivation does not match it (e.g. 101-1487560's notice sets 60 days,
    not 2 months). A verified deadline is exposed separately and wins over
    both derived fields wherever a deadline is displayed or compared. It
    goes stale only when a later deposit PUBLICATION appears; a later
    non-deposit land status does not supersede it.
    """
    import datetime as _dt

    try:
        with open(overrides_path, encoding="utf-8") as fh:
            overrides = json.load(fh).get("plans", {})
    except (FileNotFoundError, json.JSONDecodeError):
        overrides = {}
    try:
        with open(land_path, encoding="utf-8") as fh:
            land = json.load(fh).get("plans", {})
    except (FileNotFoundError, json.JSONDecodeError):
        land = {}
    for r in rows:
        info = land.get(r.get("pl_number") or "")
        _apply_deadline_override(r, info, overrides.get(r.get("pl_number") or ""))
        if not info:
            continue
        r["land_status"] = info.get("land_status")
        r["land_status_date"] = info.get("land_status_date")
        r["land_plan_id"] = info.get("land_plan_id")
        if info.get("is_deposit_publication") and info.get("land_status_date"):
            pubs = [
                d for d in (r.get("pl_date_advertise"), info["land_status_date"]) if d
            ]
            if pubs:
                latest = max(pubs)
                dl = (
                    _dt.date.fromisoformat(latest)
                    + _dt.timedelta(days=outputs.OBJECTION_WINDOW_DAYS)
                ).isoformat()
                dl2m = outputs.plus_months(latest, outputs.OBJECTION_WINDOW_MONTHS)
                if dl != r.get(
                    "objection_deadline_derived_60d_from_publication"
                ) or dl2m != r.get("objection_deadline_derived_2m_from_publication"):
                    r["objection_deadline_derived_60d_from_publication"] = dl
                    r["objection_deadline_derived_2m_from_publication"] = dl2m
                    r["deadline_source_note"] = (
                        "max(iplan, land.gov.il) publication + 60d / +2 months"
                    )
    return rows


def main():
    ap = parser_for("ginot-refresh")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.snapshots, exist_ok=True)

    council = load_council(args.council)
    features = iplan.query_plans(council, service="xplan_without_77_78")
    # Store representative points only. Boundaries are requested live in visitors' browsers.
    from ginot.mapdata import feature_collection

    prepared_map = feature_collection(features)
    os.makedirs(args.site, exist_ok=True)
    with open(f"{args.site}/plan-points.json", "w", encoding="utf-8") as points_file:
        json.dump(
            {
                "generated": today_il().isoformat(),
                "source": "Planning Administration public ArcGIS",
                "missing_geometry": prepared_map["missing_geometry"],
                "points": [f["properties"] for f in prepared_map["features"]],
            },
            points_file,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    rows = outputs.rows_from_features(features, council)
    states = tracking.load(args.status)
    # Land/override merge first so the tracking advisory sees verified
    # deadlines, not only the derived 2m estimate.
    rows = merge_land_status(rows)
    rows = merge_forum_deadline_claims(rows)
    rows, changed_defaults = tracking.merge(rows, states)
    if changed_defaults:
        tracking.save(states, args.status)
    # planner tracking data stays local - public artifacts carry only the
    # machine-derived advisory urgency flag
    for row in rows:
        row["advisory_urgent"] = row.pop("tracking_urgent_advisory", False)
        for k in ("tracking_state", "tracking_note", "tracking_updated"):
            row.pop(k, None)
    for row in rows:
        pdir = os.path.join("plans", str(row["pl_number"]).replace("/", "_"))
        os.makedirs(pdir, exist_ok=True)
        with open(os.path.join(pdir, "plan.json"), "w", encoding="utf-8") as fh:
            json.dump(row, fh, ensure_ascii=False, indent=1)
    outputs.write_csv(rows, f"{args.out}/ginot_hair_plans.csv")
    outputs.write_xlsx(rows, f"{args.out}/ginot_hair_plans.xlsx")

    feats77 = iplan.query_plans(council, service="Xplan_77_78", return_geometry=False)
    slim = [
        {
            "pl_number": f["attributes"].get("pl_number"),
            "pl_name": f["attributes"].get("pl_name"),
            "station_desc": f["attributes"].get("station_desc"),
            "mavat_url": f["attributes"].get("pl_url"),
        }
        for f in feats77
    ]

    snap_path = f"{args.snapshots}/latest.json"
    old_rows = []
    if os.path.exists(snap_path):
        with open(snap_path, encoding="utf-8") as fh:
            old_rows = json.load(fh)["rows"]
    # Carry the published recent-changes forward (owner decision 2026-12-29):
    # a run with nothing new must not empty the panel. The published feed is
    # the history, so no extra state file is needed.
    changes = diff.merge_history(
        diff.read_published_changes(
            os.path.join(args.site, "api", "v1", "changes.json")
        ),
        diff.diff_snapshots(old_rows, rows),
        today_il().isoformat(),
    )
    with open(f"{args.out}/changes.json", "w", encoding="utf-8") as fh:
        json.dump(
            {"date": today_il().isoformat(), "changes": changes}, fh, ensure_ascii=False
        )
    with open(snap_path, "w", encoding="utf-8") as fh:
        json.dump(
            {"date": today_il().isoformat(), "rows": rows, "plans_77_78": slim},
            fh,
            ensure_ascii=False,
        )
    import subprocess

    subprocess.run([sys.executable, "scripts/build_site_index.py"], check=False)
    page.render_site(
        rows,
        changes,
        args.site,
        base_url=args.base_url,
        permits_path="data/permit_requests.json",
        council_geojson=args.council,
    )
    badge_dir = os.path.join(args.site, "badge")
    os.makedirs(badge_dir, exist_ok=True)
    for name, msg, color in [
        ("plans", str(len(rows)), "blue"),
        ("updated", today_il().isoformat(), "green"),
    ]:
        with open(os.path.join(badge_dir, f"{name}.json"), "w") as fh:
            json.dump(
                {"schemaVersion": 1, "label": name, "message": msg, "color": color}, fh
            )
    # per-status plan-count badges (stable slugs for README links)
    from collections import Counter

    # match order matters: "במילוי תנאים להפקדה" is conditions, not deposit;
    # "הכרעה ... / אישור" is decision, not approved
    # English badge labels: Hebrew renders badly in shields badges (#30)
    slug = {
        "תנאים": ("status_conditions", "purple", "Fulfilling conditions"),
        "הפקדה": ("status_deposit", "orange", "Deposit for objections"),
        "בדיקה": ("status_review", "blue", "Planning review"),
        "הכרעה": ("status_decision", "yellow", "Decision on objections"),
        "בהליך": ("status_inproc", "brightgreen", "In approval process"),
        "אישור": ("status_approved", "green", "Approved"),
    }
    counts = Counter(r.get("station_desc") or "(ללא)" for r in rows)
    written = set()
    for st, n in sorted(counts.items()):
        fname, color, label = next(
            (v for k, v in slug.items() if k in st),
            ("status_other", "lightgrey", "Other"),
        )
        if fname in written:  # multiple statuses mapping to one slug
            fname = f"{fname}_{abs(hash(st)) % 1000}"
        written.add(fname)
        with open(os.path.join(badge_dir, f"{fname}.json"), "w") as fh:
            json.dump(
                {"schemaVersion": 1, "label": label, "message": str(n), "color": color},
                fh,
            )
    print(f"{len(rows)} plans, {len(changes)} changes, {len(slim)} in 77/78 track")


if __name__ == "__main__":
    main()
