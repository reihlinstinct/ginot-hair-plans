"""The published site must not look current when the refresh skipped.

The weekly refresh skips its work while a previous data PR awaits merge and
reports a green run; between 2026-12-15 and 2026-12-28 that left docs/data.json
stamped 2026-12-15 with no red check anywhere. These tests pin the freshness
assertion that makes that state loud.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts" / "ci"))

import check_site_freshness as freshness


def write_stamp(path: Path, value) -> Path:
    path.write_text(json.dumps({"generated": value}), encoding="utf-8")
    return path


def test_a_fresh_stamp_passes(tmp_path, capsys):
    path = write_stamp(tmp_path / "data.json", "2026-12-28")
    code = freshness.main(
        ["--path", str(path), "--max-age-days", "8", "--today", "2026-12-29"]
    )
    assert code == 0
    assert "1 day(s) old" in capsys.readouterr().out


def test_a_stamp_at_the_limit_passes(tmp_path):
    path = write_stamp(tmp_path / "data.json", "2026-12-21")
    assert (
        freshness.main(
            ["--path", str(path), "--max-age-days", "8", "--today", "2026-12-29"]
        )
        == 0
    )


def test_a_stale_stamp_fails_loudly(tmp_path, capsys):
    path = write_stamp(tmp_path / "data.json", "2026-12-15")
    code = freshness.main(
        ["--path", str(path), "--max-age-days", "8", "--today", "2026-12-29"]
    )
    assert code == 1
    assert "14 days old" in capsys.readouterr().err


def test_a_missing_file_fails_closed(tmp_path, capsys):
    code = freshness.main(
        ["--path", str(tmp_path / "absent.json"), "--today", "2026-12-29"]
    )
    assert code == 1
    assert "site freshness unknown" in capsys.readouterr().err


@pytest.mark.parametrize("value", [None, "", "15/12/2026", 20261215])
def test_an_unreadable_stamp_fails_closed(tmp_path, value):
    path = write_stamp(tmp_path / "data.json", value)
    assert freshness.main(["--path", str(path), "--today", "2026-12-29"]) == 1


def test_a_future_stamp_fails_closed(tmp_path):
    path = write_stamp(tmp_path / "data.json", "2027-01-05")
    assert freshness.main(["--path", str(path), "--today", "2026-12-29"]) == 1


@pytest.mark.parametrize("payload", ["[]", '["2026-12-15"]', '"2026-12-15"'])
def test_a_payload_that_is_not_an_object_fails_closed(tmp_path, capsys, payload):
    """A list or a bare string has no stamp: fail with a message, not a traceback."""
    path = tmp_path / "data.json"
    path.write_text(payload, encoding="utf-8")
    assert freshness.main(["--path", str(path), "--today", "2026-12-29"]) == 1
    assert "site freshness unknown" in capsys.readouterr().err
