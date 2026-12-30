"""Regression: statutory objection window is 2 calendar MONTHS, not 60 days.

Planning and Building Law 5725-1965 s.102 sets the objection window for
deposited plans at two months from the latest newspaper publication of the
deposit notice. Length and end date follow Interpretation Law 5741-1981
s.10(b): the period ends on the same day-of-month in the final month, or the
final month's last day when short (31.12 + 2m -> 28/29.02).

Rest-day postponement (s.10(c)) is deliberately NOT applied to the derived
field: the true final day can then only be LATER than the derived date, so
the derived date stays on the safe (earlier) side for filers. The legacy
+60d field is kept untouched for API compatibility.
"""

import datetime
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
from ginot import outputs, refresh


def _ms(iso: str) -> int:
    return int(
        datetime.datetime.fromisoformat(iso)
        .replace(tzinfo=datetime.timezone.utc)
        .timestamp()
        * 1000
    )


# Section: plus_months calendar rules (Interpretation Law s.10(b))


def test_plus_months_same_day_of_month():
    assert outputs.plus_months("2026-09-19", 2) == "2026-11-19"
    assert outputs.plus_months("2026-08-31", 2) == "2026-10-31"
    assert outputs.plus_months("2026-10-15", 2) == "2026-12-15"


def test_plus_months_year_boundary():
    assert outputs.plus_months("2026-12-10", 2) == "2027-02-10"


def test_plus_months_short_final_month_ends_on_its_last_day():
    assert outputs.plus_months("2025-12-31", 2) == "2026-02-28"
    assert outputs.plus_months("2027-12-31", 2) == "2028-02-29"  # leap year


def test_plus_months_empty_publication_stays_empty():
    assert outputs.plus_months("", 2) == ""


# Section: rest-day (Saturday) end is NOT postponed (documented safe side)


def test_saturday_end_is_not_postponed():
    # 2026-11-14 is a Saturday. s.10(c) would move the true final day later;
    # the derived field keeps the Saturday so it never exceeds the true date.
    assert outputs.plus_months("2026-09-14", 2) == "2026-11-14"


# Section: row_from_feature derives both fields from the publication date


def test_row_derives_60d_and_2m_from_publication():
    # HaPalmach 49 (101-1377753): newspaper publication 19.09.2026. Legacy
    # +60d shows 18.11.2026; the statutory s.102 window ends 19.11.2026.
    row = outputs.row_from_feature(
        {"pl_number": "101-1377753", "pl_date_advertise": _ms("2026-09-19")},
        None,
        None,
    )
    assert row["objection_deadline_derived_60d_from_publication"] == "2026-11-18"
    assert row["objection_deadline_derived_2m_from_publication"] == "2026-11-19"


def test_row_without_publication_derives_nothing():
    row = outputs.row_from_feature({"pl_number": "X"}, None, None)
    assert row["objection_deadline_derived_60d_from_publication"] == ""
    assert row["objection_deadline_derived_2m_from_publication"] == ""


# Section: 60d is NOT always the conservative side (pins the documented caveat)


def test_last_deposit_date_does_not_override_newspaper_date():
    row = outputs.row_from_feature(
        {
            "pl_number": "synthetic",
            "pl_date_advertise": _ms("2026-10-09"),
            "pl_last_deposit_date": _ms("2026-12-11"),
        },
        None,
        None,
    )
    assert row["pl_last_deposit_date"] == "2026-12-11"
    assert row["objection_deadline_derived_60d_from_publication"] == "2026-12-08"
    assert row["objection_deadline_derived_2m_from_publication"] == "2026-12-09"


def test_60d_can_land_after_the_statutory_2m_window():
    # Publication 15.01.2027 (non-leap year): +60d is 16.03, +2 months is the
    # statutory 15.03 - the 60d field is one day LATER, so it must not be
    # described as the conservative basis for these publication dates.
    row = outputs.row_from_feature(
        {"pl_number": "T", "pl_date_advertise": _ms("2027-01-15")}, None, None
    )
    assert row["objection_deadline_derived_60d_from_publication"] == "2027-03-16"
    assert row["objection_deadline_derived_2m_from_publication"] == "2027-03-15"
    # 31.12.2026 publication: +60d 01.03.2027 vs statutory 28.02.2027.
    row = outputs.row_from_feature(
        {"pl_number": "T", "pl_date_advertise": _ms("2026-12-31")}, None, None
    )
    assert row["objection_deadline_derived_60d_from_publication"] == "2027-03-01"
    assert row["objection_deadline_derived_2m_from_publication"] == "2027-02-28"


# Section: merge_land_status recomputes both fields from the latest publication


def test_merge_land_status_sets_2m_from_latest_publication(tmp_path):
    land = tmp_path / "land.json"
    land.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "land_status": "הפקדה",
                        "land_status_date": "2026-11-10",
                        "land_plan_id": 7,
                        "is_deposit_publication": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    rows = [
        {
            "pl_number": "P1",
            "pl_date_advertise": "2026-10-01",
            "objection_deadline_derived_60d_from_publication": "2026-11-30",
            "objection_deadline_derived_2m_from_publication": "2026-12-01",
        }
    ]
    out = refresh.merge_land_status(rows, str(land))
    # Latest publication is the land date 2026-11-10: +60d and +2 months.
    assert out[0]["objection_deadline_derived_60d_from_publication"] == "2027-01-09"
    assert out[0]["objection_deadline_derived_2m_from_publication"] == "2027-01-10"
    assert "publication" in out[0]["deadline_source_note"]


# Section: the land feed supplies the publication when the source has none


def test_land_feed_supplies_the_publication_when_the_source_has_none(tmp_path):
    """The comment on row_from_feature says the land feed can still supply an
    explicit publication when the iplan source has none. Nothing pinned that
    path: the row carries only the raw deposit date, so both derived fields
    start empty and only the land deposit publication may fill them."""
    row = outputs.row_from_feature(
        {"pl_number": "P1", "pl_last_deposit_date": _ms("2026-10-13")}, None, None
    )
    assert row["pl_last_deposit_date"] == "2026-10-13"
    assert row["objection_deadline_derived_60d_from_publication"] == ""
    assert row["objection_deadline_derived_2m_from_publication"] == ""

    land = tmp_path / "land.json"
    land.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "land_status": "\u05d4\u05e4\u05e7\u05d3\u05d4",
                        "land_status_date": "2026-10-28",
                        "land_plan_id": 7,
                        "is_deposit_publication": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    out = refresh.merge_land_status([row], str(land))
    assert out[0]["objection_deadline_derived_60d_from_publication"] == "2026-12-27"
    assert out[0]["objection_deadline_derived_2m_from_publication"] == "2026-12-28"
    assert "publication" in out[0]["deadline_source_note"]


def test_deposit_date_derives_nothing_even_when_a_land_row_exists(tmp_path):
    """The deposit fallback stays gone after the land merge: a row whose only
    date is pl_last_deposit_date derives nothing, whatever the land status
    says, as long as the land row is not itself a deposit publication."""
    row = outputs.row_from_feature(
        {"pl_number": "P2", "pl_last_deposit_date": _ms("2026-10-13")}, None, None
    )
    land = tmp_path / "land.json"
    land.write_text(
        json.dumps(
            {
                "plans": {
                    "P2": {
                        "land_status": "\u05d4\u05d7\u05dc\u05d8\u05d4",
                        "land_status_date": "2026-11-05",
                        "is_deposit_publication": False,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    out = refresh.merge_land_status([row], str(land))
    assert out[0]["land_status"] == "\u05d4\u05d7\u05dc\u05d8\u05d4"
    assert out[0]["objection_deadline_derived_60d_from_publication"] == ""
    assert out[0]["objection_deadline_derived_2m_from_publication"] == ""


# Section: verified deadline overrides (data/deadline_overrides.json)


def test_merge_land_status_applies_verified_override(tmp_path):
    """A verified deadline from the plan's signed deposit notice is attached
    next to the derived fields and survives the land-feed recomputation."""
    land = tmp_path / "land.json"
    land.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "land_status": "הפקדה",
                        "land_status_date": "2026-10-30",
                        "land_plan_id": 7,
                        "is_deposit_publication": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    overrides = tmp_path / "overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "deadline": "2026-12-29",
                        "publication_date": "2026-10-30",
                        "source": "notice 60d",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    rows = [{"pl_number": "P1", "pl_date_advertise": "2026-10-28"}]
    out = refresh.merge_land_status(rows, str(land), str(overrides))
    assert out[0]["objection_deadline_verified"] == "2026-12-29"
    assert out[0]["objection_deadline_verified_source"] == "notice 60d"
    # Derived fields still recomputed (2m disagrees with the notice here).
    assert out[0]["objection_deadline_derived_2m_from_publication"] == "2026-12-30"


def test_merge_land_status_override_without_land_info(tmp_path):
    """A bound override applies even when the land feed has no row for the
    plan (no known publication can supersede its anchor)."""
    overrides = tmp_path / "overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "plans": {
                    "PX": {
                        "deadline": "2027-01-15",
                        "publication_date": "2026-11-16",
                        "source": "x",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    rows = [{"pl_number": "PX"}]
    out = refresh.merge_land_status(rows, str(tmp_path / "none.json"), str(overrides))
    assert out[0]["objection_deadline_verified"] == "2027-01-15"


def test_merge_land_status_clears_prepopulated_verified_when_stale(tmp_path):
    """A row already enriched (e.g. from a previous snapshot merge) must lose
    its verified fields once a later publication makes the override stale."""
    land = tmp_path / "land.json"
    land.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "land_status": "הפקדה",
                        "land_status_date": "2026-11-15",
                        "land_plan_id": 7,
                        "is_deposit_publication": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    overrides = tmp_path / "overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "deadline": "2026-12-29",
                        "publication_date": "2026-10-30",
                        "source": "notice 60d",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    rows = [
        {
            "pl_number": "P1",
            "pl_date_advertise": "2026-10-28",
            "objection_deadline_verified": "2026-12-29",
            "objection_deadline_verified_source": "notice 60d",
        }
    ]
    out = refresh.merge_land_status(rows, str(land), str(overrides))
    assert not out[0]["objection_deadline_verified"]
    assert not out[0]["objection_deadline_verified_source"]
    assert out[0]["objection_deadline_derived_2m_from_publication"] == "2027-01-15"


def test_merge_land_status_rejects_unbound_override(tmp_path):
    """An override without a valid publication_date anchor never applies:
    nothing binds it to the publication it verified."""
    for entry in (
        {"deadline": "2027-01-15", "source": "x"},
        {"deadline": "2027-01-15", "publication_date": "not-a-date", "source": "x"},
    ):
        overrides = tmp_path / "overrides.json"
        overrides.write_text(json.dumps({"plans": {"PX": entry}}), encoding="utf-8")
        rows = [
            {
                "pl_number": "PX",
                "objection_deadline_verified": "2027-01-15",
                "objection_deadline_verified_source": "x",
            }
        ]
        out = refresh.merge_land_status(
            rows, str(tmp_path / "none.json"), str(overrides)
        )
        assert not out[0]["objection_deadline_verified"]
        assert not out[0]["objection_deadline_verified_source"]


def test_page_prefers_verified_deadline():
    """page._objection_deadline_iso falls back to the derived 2m field only
    when no verified deadline exists."""
    from ginot import page

    r = {
        "objection_deadline_verified": "2026-12-29",
        "objection_deadline_derived_2m_from_publication": "2026-12-30",
    }
    assert page._objection_deadline_iso(r) == "2026-12-29"
    assert (
        page._objection_deadline_iso(
            {"objection_deadline_derived_2m_from_publication": "2026-12-30"}
        )
        == "2026-12-30"
    )
    assert page._objection_deadline_iso({}) == ""


def test_page_verified_cell_marks_tooltip():
    from ginot import page

    cell = page._objection_cell(
        {
            "objection_deadline_verified": "2026-12-29",
            "objection_deadline_derived_2m_from_publication": "2026-12-30",
        }
    )
    assert "29.12.26" in cell and "title=" in cell
    plain = page._objection_cell(
        {"objection_deadline_derived_2m_from_publication": "2026-12-30"}
    )
    assert "30.12.26" in plain and "title=" not in plain


def test_merge_land_status_stale_override_rejected_on_later_publication(tmp_path):
    """A later source publication recomputes the derived dates and makes the
    override stale: it must stop winning instead of pinning a superseded
    deadline (#1081 review P2)."""
    land = tmp_path / "land.json"
    land.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "land_status": "הפקדה",
                        "land_status_date": "2026-11-15",
                        "land_plan_id": 7,
                        "is_deposit_publication": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    overrides = tmp_path / "overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "deadline": "2026-12-29",
                        "publication_date": "2026-10-30",
                        "source": "notice 60d",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    rows = [{"pl_number": "P1", "pl_date_advertise": "2026-10-28"}]
    out = refresh.merge_land_status(rows, str(land), str(overrides))
    assert not out[0]["objection_deadline_verified"]
    assert not out[0]["objection_deadline_verified_source"]
    # Derived fields recomputed from the LATER publication.
    assert out[0]["objection_deadline_derived_2m_from_publication"] == "2027-01-15"


def test_merge_land_status_override_applies_at_same_publication(tmp_path):
    """The override still wins when the latest publication is exactly the one
    it verified."""
    land = tmp_path / "land.json"
    land.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "land_status": "הפקדה",
                        "land_status_date": "2026-10-30",
                        "land_plan_id": 7,
                        "is_deposit_publication": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    overrides = tmp_path / "overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "deadline": "2026-12-29",
                        "publication_date": "2026-10-30",
                        "source": "notice 60d",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    rows = [{"pl_number": "P1", "pl_date_advertise": "2026-10-28"}]
    out = refresh.merge_land_status(rows, str(land), str(overrides))
    assert out[0]["objection_deadline_verified"] == "2026-12-29"


def test_merge_land_status_later_non_deposit_status_keeps_override(tmp_path):
    """A later NON-deposit land status (committee decision, approval, ...)
    does not supersede the verified deadline: only a later publication
    restarts the objection clock (#1081 post-merge review P2)."""
    land = tmp_path / "land.json"
    land.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "land_status": "החלטת ועדה",
                        "land_status_date": "2026-11-20",
                        "land_plan_id": 7,
                        "is_deposit_publication": False,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    overrides = tmp_path / "overrides.json"
    overrides.write_text(
        json.dumps(
            {
                "plans": {
                    "P1": {
                        "deadline": "2026-12-29",
                        "publication_date": "2026-10-30",
                        "source": "notice 60d",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    rows = [{"pl_number": "P1", "pl_date_advertise": "2026-10-28"}]
    out = refresh.merge_land_status(rows, str(land), str(overrides))
    assert out[0]["objection_deadline_verified"] == "2026-12-29"
    assert out[0]["land_status"] == "החלטת ועדה"
