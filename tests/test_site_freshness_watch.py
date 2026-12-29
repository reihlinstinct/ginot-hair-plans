"""The daily site-freshness watch: a dropped or skipped refresh must go red.

The weekly refresh can skip itself green (#564) and a scheduled fire can be
dropped; neither leaves a red check. site-freshness.yml reads the stamp the
site itself shows once a day, so a frozen site surfaces within a day.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/site-freshness.yml"


def load():
    return yaml.safe_load(WORKFLOW.read_text())


def triggers(doc):
    return doc[True] if True in doc else doc["on"]


def test_daily_watch_runs_the_check_read_only():

    doc = load()
    assert doc["permissions"] == {"contents": "read"}
    assert [c["cron"] for c in triggers(doc)["schedule"]] == ["17 5 * * *"]
    assert "workflow_dispatch" not in triggers(doc)
    assert doc["concurrency"] == {
        "group": "site-freshness",
        "cancel-in-progress": False,
    }
    job = doc["jobs"]["check"]
    assert job["permissions"] == {"contents": "read"}
    assert job["timeout-minutes"] == 5
    step = next(
        s for s in job["steps"] if "check_site_freshness.py" in s.get("run", "")
    )
    assert "--max-age-days 8" in step["run"]
    assert "docs/data.json" in step["run"]
    checkout = next(s for s in job["steps"] if "actions/checkout@" in s.get("uses", ""))
    assert checkout["with"]["persist-credentials"] is False
    text = "\n".join(str(s) for s in job["steps"])
    for forbidden in ("secrets.", "git push", "gh pr", "refresh.py", "curl", "wget"):
        assert forbidden not in text

    # The script it calls must exist in the same tree (patch ordering guard).
    assert (ROOT / "scripts/ci/check_site_freshness.py").is_file()
