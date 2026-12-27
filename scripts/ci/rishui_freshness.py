"""Summarize Rishui149 coverage using step outputs and GitHub Actions metadata.

Does not access the municipal source or change the publication data schema.
"""

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

FETCH = "Fetch active publications list (single request)"
DIFF = "Diff against baseline and write alert file"
RECORD = "Record validated live coverage"
CONFIRM_RECORD = "Confirm live coverage was recorded"
WORKFLOW = "rishui-publish-watch.yml"
HISTORY_LIMIT = 10
SUCCESS_HISTORY_LIMIT = 3
HISTORY_CALL_TIMEOUT = 4


def timestamp(value):
    try:
        parsed = dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=dt.timezone.utc
        )
    except (TypeError, ValueError):
        return None
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def last_live_fetch(runs, get_jobs, current_run):
    latest = None
    for run in runs:
        run_id = run.get("id")
        if not isinstance(run_id, int) or str(run_id) == current_run:
            continue
        if run.get("status") != "completed":
            continue
        for job in get_jobs(run_id):
            steps = {s.get("name"): s for s in job.get("steps", [])}
            fetch, diff = steps.get(FETCH, {}), steps.get(DIFF, {})
            # Pre-recorder runs validated coverage with fetch and diff alone.
            # The Jobs API conclusion can mask a tolerated recorder failure;
            # confirmation runs only when the recorder's raw outcome succeeds.
            if (RECORD in steps or CONFIRM_RECORD in steps) and any(
                steps.get(name, {}).get("conclusion") != "success"
                for name in (RECORD, CONFIRM_RECORD)
            ):
                continue
            if fetch.get("conclusion") == diff.get("conclusion") == "success":
                at = timestamp(fetch.get("completed_at"))
                if at and (latest is None or at > latest):
                    latest = at
    # Compare validated timestamps, independent of the API's run ordering.
    return latest


def report(env, previous):
    fetched_at = timestamp(env.get("LIVE_FETCHED_AT"))
    notices = env.get("NOTICE_RESULT")
    if fetched_at and notices in {"empty", "present"}:
        status = "FRESH: this run fetched and processed the live list."
        notice_text = (
            "No new or newly resolved notices were detected in this run."
            if notices == "empty"
            else "New, newly resolved, or unresolved notices were detected."
        )
        if env.get("UPSTREAM_RESULT") != "success":
            notice_text += (
                " A later watch step did not succeed; delivery is unconfirmed."
            )
        return status, fetched_at, notice_text, 0
    if env.get("WATCH_DISABLED") == "true":
        reason = "watch disabled by configuration"
    elif env.get("PUBLICATION_PR_PENDING") == "true":
        reason = "waiting for an existing publication PR"
    elif env.get("REUSED_PROBE") == "true":
        reason = "probe replay requested, not a fresh live observation"
    elif env.get("BLOCKED") == "true":
        reason = "the municipality challenged the automated request (blocked, no retry)"
    elif env.get("COVERAGE_RECORD_OUTCOME") == "failure":
        reason = "the live fetch and diff ran, but coverage could not be recorded"
    else:
        reason = "this run has no validated live fetch"
    scheduled = env.get("GITHUB_EVENT_NAME") == "schedule"
    return (
        f"STALE: {reason}.",
        previous,
        (
            "New notices and deadlines are unknown for the uncovered interval. "
            "A stored empty list is not evidence of no notices."
        ),
        int(
            scheduled
            and env.get("WATCH_DISABLED") != "true"
            and env.get("BLOCKED") != "true"
        ),
    )


def history(env):
    repo = env["GITHUB_REPOSITORY"]
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("invalid GitHub repository")
    gh = shutil.which("gh")
    if gh is None:
        raise FileNotFoundError("GitHub CLI not available")

    def api(path):
        # Runner-provided gh; paths contain a validated repository and numeric run IDs.
        completed = subprocess.run(  # noqa: S603
            [gh, "api", path],
            capture_output=True,
            check=True,
            timeout=HISTORY_CALL_TIMEOUT,
        )
        return json.loads(completed.stdout)

    prefix = f"repos/{repo}/actions"
    runs_path = f"{prefix}/workflows/{WORKFLOW}/runs"

    def jobs(run_id):
        return api(f"{prefix}/runs/{run_id}/jobs?per_page=30")["jobs"]

    current = env["GITHUB_RUN_ID"]
    recent = api(f"{runs_path}?per_page={HISTORY_LIMIT}")["workflow_runs"]
    previous = last_live_fetch(recent, jobs, current)
    if previous:
        return previous
    # Consecutive failures can fill the recent page. Ask GitHub for a small
    # page of successful runs, but still verify their fetch and diff steps.
    successes = api(f"{runs_path}?status=success&per_page={SUCCESS_HISTORY_LIMIT}")[
        "workflow_runs"
    ]
    seen = {run.get("id") for run in recent}
    return last_live_fetch(
        (run for run in successes if run.get("id") not in seen), jobs, current
    )


def record(path, env):
    payload = json.loads(path.read_text())
    groups = [payload[key] for key in ("new_in_polygon", "unresolved_new")]
    if any(not isinstance(rows, list) for rows in groups):
        raise ValueError("invalid notice payload")
    fetched_at = timestamp(env.get("FETCHED_AT"))
    if not fetched_at:
        raise ValueError("live fetch timestamp missing or invalid")
    result = "present" if any(groups) else "empty"
    with Path(env["GITHUB_OUTPUT"]).open("a") as out:
        out.write(f"fetched_at={fetched_at}\nnotice_result={result}\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["record", "history", "report"])
    p.add_argument("payload", nargs="?", type=Path)
    args = p.parse_args()
    if args.command == "record":
        record(args.payload, os.environ)
        return 0
    if args.command == "history":
        try:
            previous = history(os.environ)
        except (KeyError, OSError, ValueError, subprocess.SubprocessError):
            previous = None
        if previous:
            with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
                out.write(f"previous_fetch={previous}\n")
        return 0
    previous = timestamp(os.environ.get("LAST_VALIDATED_FETCH"))
    status, latest, detail, rc = report(os.environ, previous)
    shown = latest or "unknown (no historical live fetch verified for this run)"
    block = f"\n### Rishui149 source freshness\n\n**{status}**\n\nLast validated live fetch (UTC): {shown}.\n\n{detail}\n"
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as out:
        out.write(block)
    if status.startswith("STALE"):
        level = "error" if rc else "warning"
        print(
            f"::{level} title=Rishui149 coverage::{status} Last validated live fetch (UTC): {shown}."
        )
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
