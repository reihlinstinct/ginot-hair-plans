from ginot import diff


def row(num, st, name="n"):
    return {"pl_number": num, "pl_name": name, "station_desc": st, "mavat_url": "u"}


def test_new_removed_changed():
    old = [row("1", "אישור"), row("2", "הפקדה")]
    new = [row("2", "אישור"), row("3", "בבדיקה תכנונית")]
    ev = diff.diff_snapshots(old, new)
    kinds = {(e["kind"], e["pl_number"]) for e in ev}
    assert ("new", "3") in kinds
    assert ("removed", "1") in kinds
    assert ("status_change", "2") in kinds
    sc = next(e for e in ev if e["kind"] == "status_change")
    assert sc["from"] == "הפקדה" and sc["to"] == "אישור"


def test_no_changes():
    assert diff.diff_snapshots([row("1", "אישור")], [row("1", "אישור")]) == []


# Section: 30-day recent-changes history (owner decision 2026-12-29)
#
# Until 2026-12-29 every run wrote its own diff alone, so a run with nothing
# new emptied the site's recent-changes panel: the scheduled run three minutes
# after the 2026-12-29 merge would have deleted the four status changes that
# had just been published.


def test_merge_history_carries_previous_events_forward():
    previous = [
        {
            "kind": "status_change",
            "pl_number": "101-1370881",
            "from": "a",
            "to": "b",
            "date": "2026-12-29",
        }
    ]
    assert diff.merge_history(previous, [], "2026-12-30") == previous


def test_merge_history_stamps_fresh_events_with_today():
    merged = diff.merge_history(
        [], [{"kind": "new", "pl_number": "101-1"}], "2026-12-29"
    )
    assert merged == [{"kind": "new", "pl_number": "101-1", "date": "2026-12-29"}]


def test_merge_history_drops_events_older_than_the_window():
    previous = [
        {"kind": "new", "pl_number": "101-old", "date": "2026-11-28"},
        {"kind": "new", "pl_number": "101-edge", "date": "2026-11-29"},
    ]
    merged = diff.merge_history(previous, [], "2026-12-29")
    assert [event["pl_number"] for event in merged] == ["101-edge"]


def test_merge_history_keeps_today_and_history_without_duplicates():
    previous = [
        {"kind": "new", "pl_number": "101-1", "date": "2026-12-29"},
        {"kind": "new", "pl_number": "101-2", "date": "2026-12-20"},
    ]
    fresh = [{"kind": "new", "pl_number": "101-1"}]
    merged = diff.merge_history(previous, fresh, "2026-12-29")
    assert [(event["pl_number"], event["date"]) for event in merged] == [
        ("101-1", "2026-12-29"),
        ("101-2", "2026-12-20"),
    ]


def test_merge_history_is_newest_first_then_by_plan():
    previous = [
        {"kind": "new", "pl_number": "101-2", "date": "2026-12-28"},
        {"kind": "new", "pl_number": "101-1", "date": "2026-12-29"},
        {"kind": "new", "pl_number": "101-3", "date": "2026-12-29"},
    ]
    merged = diff.merge_history(previous, [], "2026-12-29")
    assert [event["pl_number"] for event in merged] == ["101-3", "101-1", "101-2"]


def test_merge_history_skips_junk_entries():
    previous = ["nonsense", {"pl_number": "no-date-kind"}, {"date": "not-a-date"}]
    merged = diff.merge_history(previous, [], "2026-12-29")
    assert merged == [{"pl_number": "no-date-kind", "date": "2026-12-29"}]


def test_read_published_changes_is_fail_soft(tmp_path):
    assert diff.read_published_changes(tmp_path / "absent.json") == []
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert diff.read_published_changes(broken) == []
    not_list = tmp_path / "object.json"
    not_list.write_text('{"changes": []}', encoding="utf-8")
    assert diff.read_published_changes(not_list) == []
    good = tmp_path / "good.json"
    good.write_text('[{"kind": "new", "pl_number": "101-1"}, 7]', encoding="utf-8")
    assert diff.read_published_changes(good) == [{"kind": "new", "pl_number": "101-1"}]
