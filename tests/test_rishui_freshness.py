"""Source-free regression tests for the Rishui149 coverage signal."""

import importlib.util
import os
import subprocess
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


@pytest.mark.parametrize(
    ("notice", "upstream"), [("present", "failure"), ("empty", "skipped")]
)
def test_fresh_data_with_unconfirmed_delivery_is_labeled(notice, upstream):
    assert (
        "delivery is unconfirmed"
        in rf.report(
            {
                **DAILY,
                "LIVE_FETCHED_AT": NOW,
                "NOTICE_RESULT": notice,
                "UPSTREAM_RESULT": upstream,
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


def test_history_selects_newest_validated_timestamp_from_unsorted_runs():
    def jobs(run_id):
        return [
            {
                "steps": [
                    {
                        "name": rf.FETCH,
                        "conclusion": "success",
                        "completed_at": NOW if run_id == 1 else PAST,
                    },
                    {"name": rf.DIFF, "conclusion": "success"},
                ]
            }
        ]

    runs = [{"id": i, "status": "completed"} for i in (2, 1)]
    assert rf.last_live_fetch(runs, jobs, "3") == NOW


@pytest.mark.parametrize(
    ("record", "confirmation", "expected"),
    [
        ("success", "success", NOW),
        ("failure", "success", PAST),
        ("success", "skipped", PAST),  # A tolerated failure can look successful.
        ("success", "failure", PAST),
        ("success", "cancelled", PAST),
        ("success", None, PAST),
        ("skipped", "skipped", PAST),
        (None, "success", PAST),
    ],
)
def test_history_requires_confirmed_recorder_outcome(record, confirmation, expected):
    def jobs(run_id):
        steps = [
            {
                "name": rf.FETCH,
                "conclusion": "success",
                "completed_at": NOW if run_id == 2 else PAST,
            },
            {"name": rf.DIFF, "conclusion": "success"},
        ]
        if run_id == 2:
            for name, result in (
                (rf.RECORD, record),
                (rf.CONFIRM_RECORD, confirmation),
            ):
                if result is not None:
                    steps.append({"name": name, "conclusion": result})
        return [{"steps": steps}]

    runs = [{"id": i, "status": "completed"} for i in (2, 1)]
    assert rf.last_live_fetch(runs, jobs, "3") == expected


@pytest.mark.parametrize("recent_validated", [False, True])
def test_history_has_small_bounded_lookup(monkeypatch, recent_validated):
    import json
    from types import SimpleNamespace

    calls = []

    def fake_api(args, *, capture_output, check, timeout):
        url = args[-1]
        calls.append((url, timeout))
        if "/workflows/" in url:
            if url.endswith("?per_page=10"):
                return payload({"workflow_runs": [{"id": 54, "status": "completed"}]})
            assert url.endswith("?status=success&per_page=3")
            return payload(
                {
                    "workflow_runs": [
                        {"id": i, "status": "completed"} for i in (54, 43, 42)
                    ]
                }
            )
        assert url.endswith("/jobs?per_page=30")
        run_id = int(url.split("/runs/")[1].split("/")[0])
        if run_id == 43:
            # A green replay has no successful live fetch; reject it.
            fetch, diff = "skipped", "success"
        elif run_id == 54 and not recent_validated:
            fetch, diff = "failure", "skipped"
        else:
            fetch = diff = "success"
        return payload(
            {
                "jobs": [
                    {
                        "steps": [
                            {
                                "name": rf.FETCH,
                                "conclusion": fetch,
                                "completed_at": NOW if run_id == 54 else PAST,
                            },
                            {"name": rf.DIFF, "conclusion": diff},
                        ]
                    }
                ]
            }
        )

    def payload(data):
        return SimpleNamespace(stdout=json.dumps(data).encode())

    monkeypatch.setattr(rf.shutil, "which", lambda _: "/fake/gh")
    monkeypatch.setattr(rf.subprocess, "run", fake_api)
    assert rf.history({"GITHUB_REPOSITORY": "example/repo", "GITHUB_RUN_ID": "55"}) == (
        NOW if recent_validated else PAST
    )
    assert len(calls) == (2 if recent_validated else 5)
    assert all(timeout == 4 for _, timeout in calls)


def test_workflow_requires_checked_out_guard_before_vpn_or_fetch():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/rishui-publish-watch.yml").read_text()
    )
    steps = workflow["jobs"]["rishui-publish-watch"]["steps"]
    by_name = {s.get("name"): s for s in steps}
    assert (
        "steps.pending.outcome == 'success'"
        in next(s for s in steps if s.get("id") == "watch_checkout")["if"]
    )
    assert {rf.FETCH, rf.DIFF} <= set(by_name)
    required = {
        "success()",
        "steps.pending.outcome == 'success'",
        "steps.pending.outputs.pending == 'false'",
        "steps.watch_checkout.outcome == 'success'",
        "inputs.reuse_probe_run_id == ''",
    }
    for name in (
        "Install VPN transport packages",
        "Bring up owner-operated L2TP/IPsec tunnel",
        rf.FETCH,
    ):
        condition = by_name[name]["if"].removeprefix("${{").removesuffix("}}")
        assert {clause.strip() for clause in condition.split("&&")} == required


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


def test_blocked_municipal_challenge_is_stale_without_daily_failure():
    status, last, detail, code = rf.report({**DAILY, "BLOCKED": "true"}, PAST)
    assert status.startswith("STALE") and last == PAST and code == 0
    assert "blocked" in status and "not evidence" in detail


def test_workflow_tolerates_only_the_challenge_exit_code():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/rishui-publish-watch.yml").read_text()
    )
    watch = workflow["jobs"]["rishui-publish-watch"]
    steps = watch["steps"]
    fetch = next(s for s in steps if s.get("id") == "fetch")
    blocked = next(s for s in steps if s.get("id") == "blocked")
    assert fetch["continue-on-error"] is True
    assert "payload_ready=true" in fetch["run"]
    reuse = next(s for s in steps if s.get("id") == "reuse")
    assert "payload_ready=true" in reuse["run"]
    guard = (
        "steps.fetch.outputs.payload_ready == 'true'"
        " || steps.reuse.outputs.payload_ready == 'true'"
    )
    assert "steps.fetch.outcome == 'failure'" in blocked["if"]
    assert blocked["env"]["FETCH_EXIT"] == "${{ steps.fetch.outputs.exit_code }}"
    assert '!= "75"' in blocked["run"]
    for name in (rf.DIFF, "Stage publication data PR"):
        condition = next(s for s in steps if s.get("name") == name)["if"]
        assert guard in condition
        assert "steps.pending.outputs.pending != 'true'" in condition
    assert watch["outputs"]["blocked"] == "${{ steps.blocked.outputs.blocked }}"


def _blocked_step_run():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/rishui-publish-watch.yml").read_text()
    )
    steps = workflow["jobs"]["rishui-publish-watch"]["steps"]
    return next(s for s in steps if s.get("id") == "blocked")["run"]


@pytest.mark.parametrize(
    ("exit_code", "expected"),
    [("75", 0), ("2", 1), ("0", 1), ("1", 1), ("137", 1), ("", 1)],
)
def test_blocked_step_only_tolerates_the_challenge_exit(tmp_path, exit_code, expected):
    output = tmp_path / "out"
    output.write_text("")
    result = subprocess.run(
        ["bash", "-e", "-c", _blocked_step_run()],
        env={**os.environ, "FETCH_EXIT": exit_code, "GITHUB_OUTPUT": str(output)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == expected
    assert ("blocked=true" in output.read_text()) == (expected == 0)


def test_summary_receives_the_blocked_state():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/rishui-publish-watch.yml").read_text()
    )
    env = workflow["jobs"]["summary"]["steps"][-1]["env"]
    assert env["BLOCKED"] == "${{ needs.rishui-publish-watch.outputs.blocked }}"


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
    confirmation = next(s for s in steps if s.get("name") == rf.CONFIRM_RECORD)
    assert coverage["name"] == rf.RECORD
    assert "continue-on-error" not in confirmation
    assert (
        confirmation["if"]
        == "${{ !cancelled() && steps.coverage.outcome == 'success' }}"
    )
    assert steps.index(confirmation) > steps.index(staging)
    # A blocked fetch leaves no payload: never stage a PR from one.
    assert (
        staging["if"] == "${{ steps.pending.outputs.pending != 'true' && "
        "(steps.fetch.outputs.payload_ready == 'true' || "
        "steps.reuse.outputs.payload_ready == 'true') }}"
    )
    assert (
        workflow["jobs"]["rishui-publish-watch"]["outputs"]["coverage_record_outcome"]
        == "${{ steps.coverage.outcome }}"
    )
    summary_env = workflow["jobs"]["summary"]["steps"][-1]["env"]
    assert (
        summary_env["COVERAGE_RECORD_OUTCOME"]
        == "${{ needs.rishui-publish-watch.outputs.coverage_record_outcome }}"
    )
    status, at, _, code = rf.report(
        {**DAILY, "COVERAGE_RECORD_OUTCOME": "failure"}, PAST
    )
    assert (
        status
        == "STALE: the live fetch and diff ran, but coverage could not be recorded."
    )
    assert at == PAST and code == 1
    assert (
        "no validated live fetch"
        in rf.report({**DAILY, "COVERAGE_RECORD_OUTCOME": "skipped"}, PAST)[0]
    )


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
