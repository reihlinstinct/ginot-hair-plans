"""Daily active-publications diff for the Rishui149 watch (issue #527).

Scope: the seven council neighborhoods AND a parcel inside the council
polygon, or explicit official-address point evidence for unknown parcel joins.
Rewrites the baseline (inside + unresolved rows) and reports new or newly
resolved rows. First run seeds the baseline without an alert storm.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publication_points import load_points, resolve_official_points
from rishui_publish import (
    SCOPE_SCHN,
    address_parcels_from_rows,
    detect_new,
    fill_deadlines,
    load_parcel_keys,
    load_permit_rows,
    publication_windows_from_rows,
    resolve_in_polygon,
    resolve_parcel_fallbacks,
    tik_parcels_from_rows,
)


def load_rows(path: Path) -> list[dict] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def dropped_rows(
    old_rows: list[dict], in_scope: list[dict], new_rows: list[dict]
) -> list[dict]:
    """Baseline rows that left because the resolver placed them outside.

    A row leaves the baseline legitimately only when it was unresolved and its
    tik then resolved to out-of-polygon (#527). A row that simply vanished from
    the source, and a row that was already in scope, are not explained this
    way: the data-automerge guard reads this list to tell a correction from a
    bad scrape, so silence here must keep refusing the shrink.
    """
    kept = {r.get("myIndex") for r in in_scope}
    current = {r.get("myIndex"): r for r in new_rows}
    dropped = []
    for row in old_rows:
        index = row.get("myIndex")
        if index in kept or row.get("in_polygon") is not None:
            continue
        now = current.get(index)
        if not now or now.get("in_polygon") is not False:
            continue
        dropped.append(
            {
                "myIndex": index,
                "tik_num": row.get("tik_num"),
                "street": row.get("street"),
                "house_number": row.get("house_number"),
                "neighborhood": row.get("neighborhood"),
                "in_polygon": False,
            }
        )
    return dropped


def update(
    old_rows: list[dict] | None, new_rows: list[dict]
) -> tuple[list[dict], dict, bool]:
    """Return (baseline_to_write, alert_payload, seeded).

    Baseline keeps in-polygon rows plus unresolved-tik rows (so an unresolved
    row is not re-flagged daily); out-of-polygon rows are dropped (issue #527:
    the ingest ignores everything outside the polygon).
    """
    in_scope = [r for r in new_rows if r["in_polygon"] is not False]
    if old_rows is None:
        return (
            in_scope,
            {
                "new_in_polygon": [],
                "unresolved_new": [],
                "dropped_out_of_polygon": [],
            },
            True,
        )
    fresh = detect_new(old_rows, new_rows)
    # A baseline row whose tik later resolves (the tracker learns its parcel)
    # is not "new" by myIndex, but entering the polygon IS alertable.
    old_flags = {r.get("myIndex"): r.get("in_polygon") for r in old_rows}
    resolved = [
        r
        for r in new_rows
        if r["in_polygon"] is True
        and r["myIndex"] in old_flags
        and old_flags[r["myIndex"]] is not True
    ]
    payload = {
        "new_in_polygon": [r for r in fresh if r["in_polygon"] is True] + resolved,
        "unresolved_new": [r for r in fresh if r["in_polygon"] is None],
        "dropped_out_of_polygon": dropped_rows(old_rows, in_scope, new_rows),
    }
    return in_scope, payload, False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--old", required=True, help="committed baseline JSON (may not exist)"
    )
    parser.add_argument("--new", required=True, help="freshly fetched JSON")
    parser.add_argument("--permits", required=True, help="data/permit_requests.json")
    parser.add_argument(
        "--parcels", required=True, help="data/ginot_hair_parcels.geojson"
    )
    parser.add_argument(
        "--point-evidence",
        default="data/publication_point_evidence.json",
        help="curated municipal-address point evidence for unresolved joins",
    )
    parser.add_argument(
        "--council",
        default="data/council_ginot_hair.geojson",
        help="council boundary GeoJSON (repo-root relative default)",
    )
    parser.add_argument("--out-active", required=True, help="baseline to write")
    parser.add_argument("--out-new", required=True, help="alert payload to write")
    args = parser.parse_args(argv)

    old_rows = load_rows(Path(args.old))
    new_rows = json.loads(Path(args.new).read_text(encoding="utf-8"))
    permit_rows = load_permit_rows(Path(args.permits))
    parcel_keys = load_parcel_keys(Path(args.parcels))
    resolve_in_polygon(new_rows, tik_parcels_from_rows(permit_rows), parcel_keys)
    resolve_official_points(
        new_rows, load_points(Path(args.point_evidence)), Path(args.council), SCOPE_SCHN
    )
    # Curated point evidence runs first and is never overruled; the declared
    # parcel and address fallbacks only fill what is still unknown.
    resolve_parcel_fallbacks(
        new_rows, address_parcels_from_rows(permit_rows), parcel_keys
    )
    fill_deadlines(new_rows, publication_windows_from_rows(permit_rows))
    baseline, payload, seeded = update(old_rows, new_rows)
    write_json(Path(args.out_active), baseline)
    write_json(Path(args.out_new), payload)
    if not seeded:
        old_flags = {r.get("myIndex"): r.get("in_polygon") for r in old_rows or []}
        for row in baseline:
            if (
                old_flags.get(row.get("myIndex")) is True
                and row["in_polygon"] is not True
            ):
                # A once-resolved row falling back to unknown (e.g. its
                # evidence record was removed) is not fresh and not
                # "resolved", so update() stays silent; surface it here.
                print(
                    f"  REGRESSED {row['tik_num']} | {row.get('street')} "
                    f"{row.get('house_number')} | was in-polygon, now unresolved"
                )
    if seeded:
        print(
            f"seeded baseline with {len(baseline)} in-scope publications; no alert entries"
        )
    else:
        print(
            f"{len(payload['new_in_polygon'])} new in-polygon publication(s); "
            f"{len(payload['unresolved_new'])} unresolved (tik not in tracker)"
        )
        for row in payload["new_in_polygon"] + payload["unresolved_new"]:
            deadline = row["objection_deadline"] or "-"
            marker = "" if row["in_polygon"] else " [UNRESOLVED]"
            source = row.get("in_polygon_source")
            if source == "publication_point_evidence":
                marker += " [POINT-EVIDENCE]"
            elif source == "declared_parcel":
                marker += " [DECLARED-PARCEL]"
            elif source == "address_parcel_fallback":
                marker += " [ADDRESS-PARCEL]"
            print(
                f"  NEW {row['tik_num']} | {row['street']} {row['house_number']} | "
                f"{row['neighborhood']} | published {row['publication_date']} | deadline {deadline}{marker}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
