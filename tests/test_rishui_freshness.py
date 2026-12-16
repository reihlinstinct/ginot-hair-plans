"""Source-free regression tests for the Rishui149 coverage signal."""

import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "rishui_freshness", ROOT / "scripts/ci/rishui_freshness.py"
)
rf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rf)
NOW = "2026-12-12T20:01:00Z"
PAST = "2026-12-05T13:44:00Z"
DAILY = {"GITHUB_EVENT_NAME": "schedule", "UPSTREAM_RESULT": "success"}


@pytest.mark.parametrize("reason", [{}, {"PUBLICATION_PR_PENDING": "true"}])
def test_daily_miss_is_stale_even_if_upstream_success(reason):
    status, last, detail, code = rf.report({**DAILY, **reason}, PAST)
    assert status.startswith("STALE") and last == PAST and code == 1
    assert "unknown" in detail and "not evidence" in detail


def test_missing_history_does_not_hide_failure():
    assert rf.report({**DAILY, "UPSTREAM_RESULT": "failure"}, None)[1::2] == (None, 1)


@pytest.mark.parametrize("result", ["empty", "present"])
def test_live_freshness_is_separate_from_notice_count(result):
    status, last, detail, code = rf.report(
        {**DAILY, "LIVE_FETCHED_AT": NOW, "NOTICE_RESULT": result}, PAST
    )
    assert status.startswith("FRESH") and last == NOW and code == 0
    assert ("No new" in detail) == (result == "empty")


def test_fetch_or_parse_alone_does_not_count():
    for outputs in ({"LIVE_FETCHED_AT": NOW}, {"NOTICE_RESULT": "empty"}):
        assert rf.report({**DAILY, **outputs}, PAST)[-1] == 1


def test_fresh_data_with_failed_delivery_is_labeled():
    assert (
        "delivery is unconfirmed"
        in rf.report(
            {
                **DAILY,
                "LIVE_FETCHED_AT": NOW,
                "NOTICE_RESULT": "present",
                "UPSTREAM_RESULT": "failure",
            },
            PAST,
        )[2]
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"WATCH_DISABLED": "true"},
        {"GITHUB_EVENT_NAME": "workflow_dispatch", "REUSED_PROBE": "true"},
    ],
)
def test_disabled_or_replay_is_stale_without_daily_failure(overrides):
    status, last, _, code = rf.report({**DAILY, **overrides}, PAST)
    assert status.startswith("STALE") and last == PAST and code == 0


def test_history_requires_the_live_fetch_and_diff_steps():
    def job(fetch, diff):
        return [
            {
                "steps": [
                    {"name": rf.FETCH, "conclusion": fetch, "completed_at": PAST},
                    {"name": rf.DIFF, "conclusion": diff},
                ]
            }
        ]

    recorded = {
        5: job("success", "success"),
        4: job("skipped", "success"),
        3: job("failure", "skipped"),
        2: job("success", "failure"),
        1: job("success", "success"),
    }
    runs = [{"id": i, "status": "completed"} for i in (5, 4, 3, 2, 1)]
    assert rf.last_live_fetch(runs, recorded.__getitem__, "5") == PAST
    assert rf.last_live_fetch(runs[:-1], recorded.__getitem__, "5") is None


def test_workflow_checks_coverage_even_when_summary_fails():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/rishui-publish-watch.yml").read_text()
    )
    watch, summary = (workflow["jobs"][k] for k in ("rishui-publish-watch", "summary"))
    assert summary["if"] == "always()"
    assert summary["steps"][-1]["if"] == "${{ always() }}"
    assert "continue-on-error" not in summary["steps"][-1]
    assert (
        "steps.fetch.outcome == 'success'"
        in next(s for s in watch["steps"] if s.get("id") == "coverage")["if"]
    )
    assert set(workflow.get("on") or workflow[True]) == {
        "schedule",
        "workflow_dispatch",
    }


@pytest.mark.parametrize(
    "payload, expected",
    [
        ('{"new_in_polygon": [], "unresolved_new": []}', "empty"),
        ('{"new_in_polygon": [], "unresolved_new": [{}]}', "present"),
    ],
)
def test_record_publishes_timestamp_and_payload_class(tmp_path, payload, expected):
    src, dest = tmp_path / "fixture.json", tmp_path / "output"
    src.write_text(payload)
    rf.record(src, {"FETCHED_AT": NOW, "GITHUB_OUTPUT": str(dest)})
    assert dest.read_text() == f"fetched_at={NOW}\nnotice_result={expected}\n"


def test_cli_marks_scheduled_miss_red_and_writes_summary(tmp_path, monkeypatch, capsys):
    summary = tmp_path / "summary"
    for key, value in DAILY.items():
        monkeypatch.setenv(key, value)
    for key in ("LIVE_FETCHED_AT", "NOTICE_RESULT", "WATCH_DISABLED"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("LAST_VALIDATED_FETCH", PAST)

    def forbidden(env):
        pytest.fail("summary must not read GitHub Actions metadata")

    monkeypatch.setattr(rf, "history", forbidden)
    monkeypatch.setattr("sys.argv", ["rishui_freshness.py", "report"])
    assert rf.main() == 1
    assert f"Last validated live fetch (UTC): {PAST}" in summary.read_text()
    assert "::error title=Rishui149 coverage::STALE" in capsys.readouterr().out


def test_coverage_record_failure_is_reported_without_gating_data_staging():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/rishui-publish-watch.yml").read_text()
    )
    steps = workflow["jobs"]["rishui-publish-watch"]["steps"]
    coverage = next(s for s in steps if s.get("id") == "coverage")
    staging = next(s for s in steps if s.get("name") == "Stage publication data PR")
    assert coverage["continue-on-error"] is True
    assert staging["if"] == "${{ steps.pending.outputs.pending != 'true' }}"
    assert rf.report(DAILY, PAST)[-1] == 1


def test_history_uses_existing_watch_token_and_summary_consumes_only_timestamp():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/rishui-publish-watch.yml").read_text()
    )
    watch, summary = (workflow["jobs"][k] for k in ("rishui-publish-watch", "summary"))
    read = next(s for s in watch["steps"] if s.get("id") == "history")
    assert watch["permissions"]["actions"] == "read"
    assert summary["permissions"] == {"contents": "read"}
    assert read["run"].endswith("rishui_freshness.py history")
    assert read["continue-on-error"] is True
    assert "steps.watch_checkout.outcome == 'success'" in read["if"]
    assert "GH_TOKEN" not in summary["steps"][-1]["env"]
    assert "LAST_VALIDATED_FETCH" in summary["steps"][-1]["env"]


def test_history_cli_exposes_only_validated_timestamp(tmp_path, monkeypatch):
    output = tmp_path / "history-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr(rf, "history", lambda env: PAST)
    monkeypatch.setattr("sys.argv", ["rishui_freshness.py", "history"])
    assert rf.main() == 0
    assert output.read_text() == f"previous_fetch={PAST}\n"
