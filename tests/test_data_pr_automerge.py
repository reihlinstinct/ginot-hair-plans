"""Guard tests for the data-PR auto-merge mechanism (issue #1037).

The auto-merge workflow ships disabled (DATA_AUTOMERGE_ENABLED kill
switch) and may only ever touch data-only PRs. These tests pin the guard's
allowlist, JSON sanity, secrets/PII scan and the workflow's kill-switch
gate so a future edit cannot silently widen what merges itself.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts" / "ci"))
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import data_pr_automerge
from data_pr_automerge import (
    PRODUCER_PREFIXES,
    added_line_clean,
    added_lines,
    check_pr,
    file_text_at_ref,
    il_id_valid,
    json_sane,
    path_allowed,
)

WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "data-automerge.yml"
SCRIPT = Path(__file__).parent.parent / "scripts" / "ci" / "data_pr_automerge.py"

BASE_FILES = {
    "data/permit_requests.json",
    "data/publications_active.json",
    "docs/index.json",
}


# Section: path allowlist


@pytest.mark.parametrize(
    "filename",
    [
        "data/permit_requests.json",
        "docs/index.json",
        "docs/index.html",
        "docs/data.json",
        "docs/permits.html",
        "docs/permits-default.html",
        "docs/permit-ids.json",
        "docs/permit-points.json",
        "docs/publications_active.json",
        "docs/api/v1/plans.json",
        "docs/api/v1/permits.json",
        "docs/api/v1/changes.json",
        "docs/api/v1/meta.json",
        "docs/en/index.html",
        "docs/ar/permits.html",
        "docs/ru/permits-default.html",
        "docs/am/index.html",
        "docs/fr/permits.html",
    ],
)
def test_allowlist_accepts_producer_paths(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is None


def test_allowlist_accepts_new_badge_files():
    assert path_allowed("docs/badge/parcel-30038-30.json", "added", BASE_FILES) is None


@pytest.mark.parametrize(
    "filename",
    [
        # Rendered site outputs the weekly refresh regenerates (#1295 refused 73).
        "docs/about.html",
        "docs/accessibility.html",
        "docs/email.html",
        "docs/rows.html",
        "docs/feed.xml",
        "docs/open.json",
        "docs/og.png",
        "docs/plan-points.json",
        "docs/en/about.html",
        "docs/ru/rows.html",
        "docs/badge/plans.json",
        "docs/badge/status_conditions.json",
        "docs/badge/status_deposit.json",
        "docs/badge/status_review.json",
        "docs/badge/status_decision.json",
        "docs/badge/status_inproc.json",
        "docs/badge/status_approved.json",
        "docs/badge/status_other.json",
        "docs/badge/status_other_417.json",
        "docs/badge/updated.json",
        "docs/reviews/og_101-1590439.png",
        "docs/reviews/talking_points_101-1590439.html",
        "plans/101-1366053/plan.json",
        "out/changes.json",
        "out/ginot_hair_plans.csv",
        "out/ginot_hair_plans.xlsx",
        "snapshots/latest.json",
    ],
)
def test_allowlist_accepts_refresh_outputs(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is None


@pytest.mark.parametrize(
    "filename",
    [
        "docs/evil.html",
        "docs/design/rows.html",
        "docs/badge/status_unknown.json",
        "docs/reviews/og_999999.png",
        "docs/reviews/talking_points_101-1590439.js",
        "plans/101-1366053/other.json",
        "plans/101-1366053/plan.json.bak",
        "out/secret.txt",
        "out/changes.json.bak",
        "snapshots/old.json",
    ],
)
def test_allowlist_rejects_paths_that_look_like_refresh_outputs(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is not None


def test_allowlist_still_rejects_added_refresh_outputs():
    assert path_allowed("out/changes.json", "added", BASE_FILES) is not None
    assert path_allowed("plans/101-1366053/plan.json", "added", BASE_FILES) is not None


@pytest.mark.parametrize(
    "filename",
    [
        "src/ginot/i18n/__init__.py",
        "scripts/ci/data_pr_automerge.py",
        ".github/workflows/data-automerge.yml",
        "tests/test_data_pr_automerge.py",
        "docs/design/anything.md",
        "docs/TRIAGE.md",
        "docs/filter-links.js",
        "data/council_ginot_hair.geojson",
        "requirements.txt",
    ],
)
def test_allowlist_rejects_non_data_paths(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is not None


def test_allowlist_rejects_new_data_files():
    assert path_allowed("data/brand_new.json", "added", BASE_FILES) is not None


@pytest.mark.parametrize("status", ["removed", "renamed"])
def test_allowlist_rejects_deletions_and_renames(status):
    assert path_allowed("data/permit_requests.json", status, BASE_FILES) is not None


def test_allowlist_rejects_modified_badge_path_outside_pattern():
    assert path_allowed("docs/badge/evil.json", "added", BASE_FILES) is not None


# Section: JSON sanity


def test_json_sane_accepts_list_growth_within_bounds():
    base = json.dumps([1, 2, 3, 4])
    head = json.dumps([1, 2, 3, 4, 5, 6])
    assert json_sane("data/x.json", base, head) is None


def test_json_sane_accepts_small_window_growth():
    """docs/api/v1/changes.json held 1 entry and grew to 4 over a two-week gap."""
    assert (
        json_sane("docs/api/v1/changes.json", json.dumps([1]), json.dumps([1, 2, 3, 4]))
        is None
    )


@pytest.mark.parametrize("base_len,head_len", [(9, 0), (1, 0), (9, 4), (4, 1)])
def test_json_sane_refuses_a_short_list_shrinking_below_half(base_len, head_len):
    """A short list may grow by slack, but it may not empty out or halve away."""
    assert (
        json_sane(
            "docs/api/v1/changes.json",
            json.dumps(list(range(base_len))),
            json.dumps(list(range(head_len))),
        )
        is not None
    )


def test_json_sane_accepts_a_short_list_shrinking_within_half():
    assert (
        json_sane(
            "docs/api/v1/changes.json",
            json.dumps(list(range(9))),
            json.dumps(list(range(5))),
        )
        is None
    )


def test_json_sane_rejects_small_list_moving_more_than_the_slack():
    assert (
        json_sane(
            "docs/api/v1/changes.json", json.dumps([1]), json.dumps(list(range(20)))
        )
        is not None
    )


def test_json_sane_rejects_mass_shrink():
    base = json.dumps(list(range(100)))
    head = json.dumps(list(range(10)))
    assert json_sane("data/x.json", base, head) is not None


PUBLICATIONS_BASE = [
    {"myIndex": 100 + i, "tik_num": f"2026/{i:04d}.00", "in_polygon": None}
    for i in range(116)
] + [
    {"myIndex": 900 + i, "tik_num": f"2026/9{i:03d}.00", "in_polygon": True}
    for i in range(10)
]


def _resolved_alert(base_rows):
    return json.dumps(
        {
            "new_in_polygon": [],
            "unresolved_new": [],
            "dropped_out_of_polygon": [
                {**row, "in_polygon": False}
                for row in base_rows
                if row["in_polygon"] is None
            ],
        }
    )


def test_publications_shrink_explained_by_resolution_is_sane():
    """126 -> 10 on 2026-12-29: 116 unresolved tiks finally resolved out."""
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    head += [{"myIndex": 1000, "tik_num": "2026/1000.00", "in_polygon": None}]
    for path in sorted(data_pr_automerge.PUBLICATIONS_ACTIVE_PATHS):
        explain = data_pr_automerge.partial(
            data_pr_automerge.publications_shrink_unexplained,
            alert_text=_resolved_alert(PUBLICATIONS_BASE),
        )
        assert (
            json_sane(path, json.dumps(PUBLICATIONS_BASE), json.dumps(head), explain)
            is None
        )


def test_publications_shrink_still_refused_without_the_explainer():
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    reason = json_sane(
        "data/publications_active.json", json.dumps(PUBLICATIONS_BASE), json.dumps(head)
    )
    assert reason is not None and "out of bounds" in reason


def test_publications_shrink_refused_without_an_alert_payload():
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    reason = data_pr_automerge.publications_shrink_unexplained(
        PUBLICATIONS_BASE, head, None
    )
    assert reason is not None and "no alert payload" in reason


def test_publications_shrink_refused_when_a_row_was_already_resolved():
    """Dropping a row that was already in scope is not a resolution."""
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True][:9]
    reason = data_pr_automerge.publications_shrink_unexplained(
        PUBLICATIONS_BASE, head, _resolved_alert(PUBLICATIONS_BASE)
    )
    assert reason is not None and "already resolved" in reason


def test_publications_shrink_refused_when_a_row_vanished_unexplained():
    """A row missing from the alert payload keeps the shrink refused."""
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    alert = json.loads(_resolved_alert(PUBLICATIONS_BASE))
    alert["dropped_out_of_polygon"] = alert["dropped_out_of_polygon"][:-1]
    reason = data_pr_automerge.publications_shrink_unexplained(
        PUBLICATIONS_BASE, head, json.dumps(alert)
    )
    assert reason is not None and "not listed" in reason


def test_publications_shrink_refused_when_alert_shape_is_wrong():
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    for alert in ("not json", "[]", '{"new_in_polygon": []}'):
        reason = data_pr_automerge.publications_shrink_unexplained(
            PUBLICATIONS_BASE, head, alert
        )
        assert reason is not None


def test_json_sane_rejects_key_set_change():
    base = json.dumps({"a": 1, "b": 2})
    head = json.dumps({"a": 1, "c": 3})
    assert json_sane("data/x.json", base, head) is not None


def test_json_sane_rejects_type_change_and_garbage():
    assert json_sane("data/x.json", "[1]", '{"a": 1}') is not None
    assert json_sane("data/x.json", "[1]", "not json") is not None


def test_json_sane_rejects_list_grown_from_empty():
    assert json_sane("data/x.json", "[]", "[1]") is not None


# Section: secrets/PII scan


@pytest.mark.parametrize(
    "line",
    [
        '"token": "ghp_' + "a" * 30 + '",',
        '"pat": "github_pat_' + "A1_" * 10 + '",',
        '"key": "sk-' + "b" * 25 + '",',
        '"secret": "-----BEGIN PRIVATE KEY-----",',
        '"password": "hunter2",',
        '"contact": "clerk@example.gov.il",',
        '"phone": "050-1234567",',
        '"owner_id": "000000018",',
    ],
)
def test_added_line_clean_flags_secrets_and_pii(line):
    assert added_line_clean(line) is not None


def test_added_line_clean_passes_public_permit_data():
    line = '"tik": "1983/0461.03", "status": "פורסם", "gush": 30038, "helka": 30'
    assert added_line_clean(line) is None


def test_il_id_valid_checksum():
    assert il_id_valid("000000018")
    assert not il_id_valid("000000019")


# Section: workflow and script contract


def test_workflow_ships_disabled_behind_kill_switch():
    text = WORKFLOW.read_text()
    assert "vars.DATA_AUTOMERGE_ENABLED == 'true'" in text


def test_workflow_is_scheduled_and_dispatchable_with_timeout():
    text = WORKFLOW.read_text()
    assert "workflow_dispatch:" in text
    assert "schedule:" in text
    assert "timeout-minutes:" in text


def test_merge_is_bound_to_validated_head_sha():
    workflow = WORKFLOW.read_text()
    assert 'sha="$MERGE_SHA"' in workflow
    assert "merge_method=merge" in workflow
    assert "merge_method=squash" not in workflow
    assert "merge_method=rebase" not in workflow
    script = SCRIPT.read_text()
    assert "--admin" not in script
    # The merge call lives only in the gated workflow step, never in the
    # script itself (test_no_review_bypass.py enforces this repo-wide).
    assert "pulls/{number}/merge" not in script
    assert "mergePullRequest" not in script


def test_merge_step_is_gated_on_the_kill_switch():
    workflow = WORKFLOW.read_text()
    merge_step = workflow.split("Merge the validated PR without squashing", 1)[1]
    assert "vars.DATA_AUTOMERGE_ENABLED == 'true'" in merge_step.split("run:", 1)[0]


def test_guard_defaults_to_one_merge_per_run():
    text = SCRIPT.read_text()
    assert "default=1" in text
    assert "GITHUB_OUTPUT" in text


def test_guard_runs_from_default_branch_checkout():
    """The workflow must not checkout the PR head: the guard version on the
    default branch is the one a data PR cannot modify."""
    text = WORKFLOW.read_text()
    assert "ref:" not in text.split("steps:", 1)[1].split("run:", 1)[0]


# Section: producer prefixes


def test_producer_prefixes_cover_all_scanner_producers():

The auto-merge workflow ships disabled (DATA_AUTOMERGE_ENABLED kill
switch) and may only ever touch data-only PRs. These tests pin the guard's
allowlist, JSON sanity, secrets/PII scan and the workflow's kill-switch
gate so a future edit cannot silently widen what merges itself.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts" / "ci"))
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import data_pr_automerge
from data_pr_automerge import (
    PRODUCER_PREFIXES,
    added_line_clean,
    added_lines,
    check_pr,
    file_text_at_ref,
    il_id_valid,
    json_sane,
    path_allowed,
)

WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "data-automerge.yml"
SCRIPT = Path(__file__).parent.parent / "scripts" / "ci" / "data_pr_automerge.py"

BASE_FILES = {
    "data/permit_requests.json",
    "data/publications_active.json",
    "docs/index.json",
}


# Section: path allowlist


@pytest.mark.parametrize(
    "filename",
    [
        "data/permit_requests.json",
        "docs/index.json",
        "docs/index.html",
        "docs/data.json",
        "docs/permits.html",
        "docs/permits-default.html",
        "docs/permit-ids.json",
        "docs/permit-points.json",
        "docs/publications_active.json",
        "docs/api/v1/plans.json",
        "docs/api/v1/permits.json",
        "docs/api/v1/changes.json",
        "docs/api/v1/meta.json",
        "docs/en/index.html",
        "docs/ar/permits.html",
        "docs/ru/permits-default.html",
        "docs/am/index.html",
        "docs/fr/permits.html",
    ],
)
def test_allowlist_accepts_producer_paths(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is None


def test_allowlist_accepts_new_badge_files():
    assert path_allowed("docs/badge/parcel-30038-30.json", "added", BASE_FILES) is None


@pytest.mark.parametrize(
    "filename",
    [
        # Rendered site outputs the weekly refresh regenerates (#1295 refused 73).
        "docs/about.html",
        "docs/accessibility.html",
        "docs/email.html",
        "docs/rows.html",
        "docs/feed.xml",
        "docs/open.json",
        "docs/og.png",
        "docs/plan-points.json",
        "docs/en/about.html",
        "docs/ru/rows.html",
        "docs/badge/plans.json",
        "docs/badge/status_conditions.json",
        "docs/badge/status_deposit.json",
        "docs/badge/status_review.json",
        "docs/badge/status_decision.json",
        "docs/badge/status_inproc.json",
        "docs/badge/status_approved.json",
        "docs/badge/status_other.json",
        "docs/badge/status_other_417.json",
        "docs/badge/updated.json",
        "docs/reviews/og_101-1590439.png",
        "docs/reviews/talking_points_101-1590439.html",
        "plans/101-1366053/plan.json",
        "out/changes.json",
        "out/ginot_hair_plans.csv",
        "out/ginot_hair_plans.xlsx",
        "snapshots/latest.json",
    ],
)
def test_allowlist_accepts_refresh_outputs(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is None


@pytest.mark.parametrize(
    "filename",
    [
        "docs/evil.html",
        "docs/design/rows.html",
        "docs/badge/status_unknown.json",
        "docs/reviews/og_999999.png",
        "docs/reviews/talking_points_101-1590439.js",
        "plans/101-1366053/other.json",
        "plans/101-1366053/plan.json.bak",
        "out/secret.txt",
        "out/changes.json.bak",
        "snapshots/old.json",
    ],
)
def test_allowlist_rejects_paths_that_look_like_refresh_outputs(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is not None


def test_allowlist_still_rejects_added_refresh_outputs():
    assert path_allowed("out/changes.json", "added", BASE_FILES) is not None
    assert path_allowed("plans/101-1366053/plan.json", "added", BASE_FILES) is not None


@pytest.mark.parametrize(
    "filename",
    [
        "src/ginot/i18n/__init__.py",
        "scripts/ci/data_pr_automerge.py",
        ".github/workflows/data-automerge.yml",
        "tests/test_data_pr_automerge.py",
        "docs/design/anything.md",
        "docs/TRIAGE.md",
        "docs/filter-links.js",
        "data/council_ginot_hair.geojson",
        "requirements.txt",
    ],
)
def test_allowlist_rejects_non_data_paths(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is not None


def test_allowlist_rejects_new_data_files():
    assert path_allowed("data/brand_new.json", "added", BASE_FILES) is not None


@pytest.mark.parametrize("status", ["removed", "renamed"])
def test_allowlist_rejects_deletions_and_renames(status):
    assert path_allowed("data/permit_requests.json", status, BASE_FILES) is not None


def test_allowlist_rejects_modified_badge_path_outside_pattern():
    assert path_allowed("docs/badge/evil.json", "added", BASE_FILES) is not None


# Section: JSON sanity


def test_json_sane_accepts_list_growth_within_bounds():
    base = json.dumps([1, 2, 3, 4])
    head = json.dumps([1, 2, 3, 4, 5, 6])
    assert json_sane("data/x.json", base, head) is None


def test_json_sane_accepts_small_window_growth():
    """docs/api/v1/changes.json held 1 entry and grew to 4 over a two-week gap."""
    assert (
        json_sane("docs/api/v1/changes.json", json.dumps([1]), json.dumps([1, 2, 3, 4]))
        is None
    )


@pytest.mark.parametrize("base_len,head_len", [(9, 0), (1, 0), (9, 4), (4, 1)])
def test_json_sane_refuses_a_short_list_shrinking_below_half(base_len, head_len):
    """A short list may grow by slack, but it may not empty out or halve away."""
    assert (
        json_sane(
            "docs/api/v1/changes.json",
            json.dumps(list(range(base_len))),
            json.dumps(list(range(head_len))),
        )
        is not None
    )


def test_json_sane_accepts_a_short_list_shrinking_within_half():
    assert (
        json_sane(
            "docs/api/v1/changes.json",
            json.dumps(list(range(9))),
            json.dumps(list(range(5))),
        )
        is None
    )


def test_json_sane_rejects_small_list_moving_more_than_the_slack():
    assert (
        json_sane(
            "docs/api/v1/changes.json", json.dumps([1]), json.dumps(list(range(20)))
        )
        is not None
    )


def test_json_sane_rejects_mass_shrink():
    base = json.dumps(list(range(100)))
    head = json.dumps(list(range(10)))
    assert json_sane("data/x.json", base, head) is not None


PUBLICATIONS_BASE = [
    {"myIndex": 100 + i, "tik_num": f"2026/{i:04d}.00", "in_polygon": None}
    for i in range(116)
] + [
    {"myIndex": 900 + i, "tik_num": f"2026/9{i:03d}.00", "in_polygon": True}
    for i in range(10)
]


def _resolved_alert(base_rows):
    return json.dumps(
        {
            "new_in_polygon": [],
            "unresolved_new": [],
            "dropped_out_of_polygon": [
                {**row, "in_polygon": False}
                for row in base_rows
                if row["in_polygon"] is None
            ],
        }
    )


def test_publications_shrink_explained_by_resolution_is_sane():
    """126 -> 10 on 2026-12-29: 116 unresolved tiks finally resolved out."""
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    head += [{"myIndex": 1000, "tik_num": "2026/1000.00", "in_polygon": None}]
    for path in sorted(data_pr_automerge.PUBLICATIONS_ACTIVE_PATHS):
        explain = data_pr_automerge.partial(
            data_pr_automerge.publications_shrink_unexplained,
            alert_text=_resolved_alert(PUBLICATIONS_BASE),
        )
        assert (
            json_sane(path, json.dumps(PUBLICATIONS_BASE), json.dumps(head), explain)
            is None
        )


PUBLICATIONS_PROJECTION_BASE = [
    {
        "tik_num": row["tik_num"],
        "objection_deadline": None,
        "in_polygon": row["in_polygon"],
        "publication_date": "2026-12-13",
    }
    for row in PUBLICATIONS_BASE
]


def _projection(rows):
    """The published copy: PUBLIC_FIELDS only, so no myIndex (#1302 review)."""
    return [
        {
            "tik_num": row["tik_num"],
            "objection_deadline": None,
            "in_polygon": row["in_polygon"],
            "publication_date": "2026-12-13",
        }
        for row in rows
    ]


def test_publications_shrink_explained_for_the_projection():
    """The docs copy carries no myIndex, so rows must match on tik_num."""
    head = _projection([row for row in PUBLICATIONS_BASE if row["in_polygon"] is True])
    assert all("myIndex" not in row for row in head)
    explain = data_pr_automerge.partial(
        data_pr_automerge.publications_shrink_unexplained,
        alert_text=_resolved_alert(PUBLICATIONS_BASE),
    )
    assert (
        json_sane(
            "docs/publications_active.json",
            json.dumps(PUBLICATIONS_PROJECTION_BASE),
            json.dumps(head),
            explain,
        )
        is None
    )


def test_projection_shrink_refused_when_a_tik_is_not_in_the_payload():
    head = _projection([row for row in PUBLICATIONS_BASE if row["in_polygon"] is True])
    alert = json.loads(_resolved_alert(PUBLICATIONS_BASE))
    alert["dropped_out_of_polygon"] = [
        row
        for row in alert["dropped_out_of_polygon"]
        if row["tik_num"] != PUBLICATIONS_PROJECTION_BASE[0]["tik_num"]
    ]
    reason = data_pr_automerge.publications_shrink_unexplained(
        PUBLICATIONS_PROJECTION_BASE, head, json.dumps(alert)
    )
    assert reason is not None and "not listed" in reason


def test_alert_payload_may_add_the_explanation_key():
    """The producer adds dropped_out_of_polygon; json_sane must allow it here."""
    base = json.dumps({"new_in_polygon": [], "unresolved_new": []})
    head = _resolved_alert(PUBLICATIONS_BASE)
    assert (
        json_sane(
            "data/publications_new_latest.json",
            base,
            head,
            allow_added_keys=data_pr_automerge.PUBLICATIONS_ALERT_NEW_KEYS,
        )
        is None
    )
    # Without the allowance the same change is still a key-set change.
    assert json_sane("data/publications_new_latest.json", base, head) is not None


def test_alert_payload_may_not_add_any_other_key():
    base = json.dumps({"new_in_polygon": [], "unresolved_new": []})
    head = json.dumps({"new_in_polygon": [], "unresolved_new": [], "surprise": []})
    assert (
        json_sane(
            "data/publications_new_latest.json",
            base,
            head,
            allow_added_keys=data_pr_automerge.PUBLICATIONS_ALERT_NEW_KEYS,
        )
        is not None
    )


def test_alert_payload_may_not_drop_a_key():
    base = json.dumps({"new_in_polygon": [], "unresolved_new": []})
    head = json.dumps({"unresolved_new": [], "dropped_out_of_polygon": []})
    assert (
        json_sane(
            "data/publications_new_latest.json",
            base,
            head,
            allow_added_keys=data_pr_automerge.PUBLICATIONS_ALERT_NEW_KEYS,
        )
        is not None
    )


def test_check_pr_accepts_a_realistic_publications_shrink(monkeypatch):
    """End to end: one whole sweep over a producer output like #1300's.

    Base 126 rows (116 unresolved, 10 in scope) -> head 10 in scope plus the
    alert payload that explains the drop, in both the data and docs copies.
    """
    head_rows = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    texts = {
        ("data/publications_active.json", "main"): json.dumps(PUBLICATIONS_BASE),
        ("data/publications_active.json", "headsha"): json.dumps(head_rows),
        ("docs/publications_active.json", "main"): json.dumps(
            PUBLICATIONS_PROJECTION_BASE
        ),
        ("docs/publications_active.json", "headsha"): json.dumps(
            _projection(head_rows)
        ),
        ("data/publications_new_latest.json", "main"): json.dumps(
            {"new_in_polygon": [], "unresolved_new": []}
        ),
        ("data/publications_new_latest.json", "headsha"): _resolved_alert(
            PUBLICATIONS_BASE
        ),
    }
    files = [
        {"filename": name, "status": "modified", "patch": None}
        for name in (
            "data/publications_active.json",
            "docs/publications_active.json",
            "data/publications_new_latest.json",
        )
    ]
    pr = {
        "number": 1300,
        "draft": False,
        "labels": [],
        "user": {"login": "reihlinstinct"},
        "head": {
            "ref": "publications/52525778435-1",
            "sha": "headsha",
            "repo": {"full_name": "reihlinstinct/ginot-hair-plans"},
        },
        "base": {"ref": "main"},
    }

    def fake_gh_api(path, method="GET", payload=None):
        if path.endswith("/check-runs?per_page=100"):
            return {
                "check_runs": [
                    {
                        "name": "test (3.11)",
                        "status": "completed",
                        "conclusion": "success",
                    }
                ]
            }
        return {"mergeable": True}

    def fake_paginated(path):
        return files if path.endswith("/files") else []

    monkeypatch.setattr(data_pr_automerge, "gh_api", fake_gh_api)
    monkeypatch.setattr(data_pr_automerge, "gh_api_paginated", fake_paginated)
    monkeypatch.setattr(
        data_pr_automerge,
        "file_text_at_ref",
        lambda repo, filename, ref: texts[(filename, ref)],
    )
    base_files = BASE_FILES | {"data/publications_new_latest.json"}
    assert check_pr("reihlinstinct/ginot-hair-plans", pr, base_files) == []


def test_check_pr_still_refuses_the_same_shrink_without_the_payload(monkeypatch):
    """Same sweep, but the producer wrote no explanation: the PR is refused."""
    head_rows = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    texts = {
        ("data/publications_active.json", "main"): json.dumps(PUBLICATIONS_BASE),
        ("data/publications_active.json", "headsha"): json.dumps(head_rows),
        ("data/publications_new_latest.json", "main"): json.dumps(
            {"new_in_polygon": [], "unresolved_new": []}
        ),
        ("data/publications_new_latest.json", "headsha"): json.dumps(
            {"new_in_polygon": [], "unresolved_new": [], "dropped_out_of_polygon": []}
        ),
    }
    files = [
        {"filename": name, "status": "modified", "patch": None}
        for name in (
            "data/publications_active.json",
            "data/publications_new_latest.json",
        )
    ]
    pr = {
        "number": 1300,
        "draft": False,
        "labels": [],
        "user": {"login": "reihlinstinct"},
        "head": {
            "ref": "publications/52525778435-1",
            "sha": "headsha",
            "repo": {"full_name": "reihlinstinct/ginot-hair-plans"},
        },
        "base": {"ref": "main"},
    }

    def fake_gh_api(path, method="GET", payload=None):
        if path.endswith("/check-runs?per_page=100"):
            return {
                "check_runs": [
                    {
                        "name": "test (3.11)",
                        "status": "completed",
                        "conclusion": "success",
                    }
                ]
            }
        return {"mergeable": True}

    monkeypatch.setattr(data_pr_automerge, "gh_api", fake_gh_api)
    monkeypatch.setattr(
        data_pr_automerge,
        "gh_api_paginated",
        lambda path: files if path.endswith("/files") else [],
    )
    monkeypatch.setattr(
        data_pr_automerge,
        "file_text_at_ref",
        lambda repo, filename, ref: texts[(filename, ref)],
    )
    base_files = BASE_FILES | {"data/publications_new_latest.json"}
    reasons = check_pr("reihlinstinct/ginot-hair-plans", pr, base_files)
    assert any("out of bounds" in reason for reason in reasons)


def test_publications_shrink_still_refused_without_the_explainer():
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    reason = json_sane(
        "data/publications_active.json", json.dumps(PUBLICATIONS_BASE), json.dumps(head)
    )
    assert reason is not None and "out of bounds" in reason


def test_publications_shrink_refused_without_an_alert_payload():
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    reason = data_pr_automerge.publications_shrink_unexplained(
        PUBLICATIONS_BASE, head, None
    )
    assert reason is not None and "no alert payload" in reason


def test_publications_shrink_refused_when_a_row_was_already_resolved():
    """Dropping a row that was already in scope is not a resolution."""
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True][:9]
    reason = data_pr_automerge.publications_shrink_unexplained(
        PUBLICATIONS_BASE, head, _resolved_alert(PUBLICATIONS_BASE)
    )
    assert reason is not None and "already resolved" in reason


def test_publications_shrink_refused_when_a_row_vanished_unexplained():
    """A row missing from the alert payload keeps the shrink refused."""
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    alert = json.loads(_resolved_alert(PUBLICATIONS_BASE))
    alert["dropped_out_of_polygon"] = alert["dropped_out_of_polygon"][:-1]
    reason = data_pr_automerge.publications_shrink_unexplained(
        PUBLICATIONS_BASE, head, json.dumps(alert)
    )
    assert reason is not None and "not listed" in reason


def test_publications_shrink_refused_when_alert_shape_is_wrong():
    head = [row for row in PUBLICATIONS_BASE if row["in_polygon"] is True]
    for alert in ("not json", "[]", '{"new_in_polygon": []}'):
        reason = data_pr_automerge.publications_shrink_unexplained(
            PUBLICATIONS_BASE, head, alert
        )
        assert reason is not None


def test_json_sane_rejects_key_set_change():
    base = json.dumps({"a": 1, "b": 2})
    head = json.dumps({"a": 1, "c": 3})
    assert json_sane("data/x.json", base, head) is not None


def test_json_sane_rejects_type_change_and_garbage():
    assert json_sane("data/x.json", "[1]", '{"a": 1}') is not None
    assert json_sane("data/x.json", "[1]", "not json") is not None


def test_json_sane_rejects_list_grown_from_empty():
    assert json_sane("data/x.json", "[]", "[1]") is not None


# Section: secrets/PII scan


@pytest.mark.parametrize(
    "line",
    [
        '"token": "ghp_' + "a" * 30 + '",',
        '"pat": "github_pat_' + "A1_" * 10 + '",',
        '"key": "sk-' + "b" * 25 + '",',
        '"secret": "-----BEGIN PRIVATE KEY-----",',
        '"password": "hunter2",',
        '"contact": "clerk@example.gov.il",',
        '"phone": "050-1234567",',
        '"owner_id": "000000018",',
    ],
)
def test_added_line_clean_flags_secrets_and_pii(line):
    assert added_line_clean(line) is not None


def test_added_line_clean_passes_public_permit_data():
    line = '"tik": "1983/0461.03", "status": "פורסם", "gush": 30038, "helka": 30'
    assert added_line_clean(line) is None


def test_il_id_valid_checksum():
    assert il_id_valid("000000018")
    assert not il_id_valid("000000019")


# Section: workflow and script contract


def test_workflow_ships_disabled_behind_kill_switch():
    text = WORKFLOW.read_text()
    assert "vars.DATA_AUTOMERGE_ENABLED == 'true'" in text


def test_workflow_is_scheduled_and_dispatchable_with_timeout():
    text = WORKFLOW.read_text()
    assert "workflow_dispatch:" in text
    assert "schedule:" in text
    assert "timeout-minutes:" in text


def test_merge_is_bound_to_validated_head_sha():
    workflow = WORKFLOW.read_text()
    assert 'sha="$MERGE_SHA"' in workflow
    assert "merge_method=merge" in workflow
    assert "merge_method=squash" not in workflow
    assert "merge_method=rebase" not in workflow
    script = SCRIPT.read_text()
    assert "--admin" not in script
    # The merge call lives only in the gated workflow step, never in the
    # script itself (test_no_review_bypass.py enforces this repo-wide).
    assert "pulls/{number}/merge" not in script
    assert "mergePullRequest" not in script


def test_merge_step_is_gated_on_the_kill_switch():
    workflow = WORKFLOW.read_text()
    merge_step = workflow.split("Merge the validated PR without squashing", 1)[1]
    assert "vars.DATA_AUTOMERGE_ENABLED == 'true'" in merge_step.split("run:", 1)[0]


def test_guard_defaults_to_one_merge_per_run():
    text = SCRIPT.read_text()
    assert "default=1" in text
    assert "GITHUB_OUTPUT" in text


def test_guard_runs_from_default_branch_checkout():
    """The workflow must not checkout the PR head: the guard version on the
    default branch is the one a data PR cannot modify."""
    text = WORKFLOW.read_text()
    assert "ref:" not in text.split("steps:", 1)[1].split("run:", 1)[0]


# Section: producer prefixes


def test_producer_prefixes_cover_all_scanner_producers():
    """Owner policy 19.11.2026: scanner data-refresh PRs auto-merge on green
    checks without review. The mavat-check producer must be included."""
    for prefix in (
        "permit-feed/",
        "weekly-refresh/",
        "mirror-ingest/",
        "publications/",
        "mavat-check/",
    ):
        assert prefix in PRODUCER_PREFIXES


# Section: large-file blob fallback


def _b64(text: str) -> str:
    import base64

    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def test_file_text_uses_contents_payload_when_present(monkeypatch):
    calls = []

    def fake_gh_api(path):
        calls.append(path)
        return {"content": _b64('{"a": 1}')}

    monkeypatch.setattr(data_pr_automerge, "gh_api", fake_gh_api)
    assert file_text_at_ref("o/r", "data/x.json", "main") == '{"a": 1}'
    assert len(calls) == 1 and "contents" in calls[0]


def test_file_text_falls_back_to_blob_api_over_1mb(monkeypatch):
    """The contents API omits content for files over 1MB; the guard must
    fetch the same bytes through the git blob API instead of failing the
    JSON sanity check (permit_mirror.json regression, PR #1058)."""
    calls = []

    def fake_gh_api(path):
        calls.append(path)
        if "contents" in path:
            return {"content": "", "sha": "deadbeef", "encoding": "none"}
        return {"content": _b64('{"big": true}')}

    monkeypatch.setattr(data_pr_automerge, "gh_api", fake_gh_api)
    assert file_text_at_ref("o/r", "data/x.json", "main") == '{"big": true}'
    assert any("git/blobs/deadbeef" in c for c in calls)


def test_file_text_fails_closed_without_content_or_sha(monkeypatch):
    monkeypatch.setattr(data_pr_automerge, "gh_api", lambda path: {})
    with pytest.raises(RuntimeError):
        file_text_at_ref("o/r", "data/x.json", "main")


def test_file_text_fails_closed_on_empty_blob(monkeypatch):
    def fake_gh_api(path):
        if "contents" in path:
            return {"content": "", "sha": "deadbeef", "encoding": "none"}
        return {"content": ""}

    monkeypatch.setattr(data_pr_automerge, "gh_api", fake_gh_api)
    with pytest.raises(RuntimeError):
        file_text_at_ref("o/r", "data/x.json", "main")


# Section: immediate trigger on check completion


def _pr_triggered_workflow_names():
    import yaml

    names = set()
    for wf in WORKFLOW.parent.glob("*.yml"):
        if wf.name == WORKFLOW.name:
            continue
        loaded = yaml.safe_load(wf.read_text())
        on = loaded.get("on", loaded.get(True))  # YAML 1.1 "on" -> True
        if isinstance(on, str):
            on = {on: None}
        if isinstance(on, list):
            on = {k: None for k in on}
        if on and "pull_request" in on:
            names.add(loaded.get("name", wf.stem))
    return names


def test_workflow_run_trigger_re_evaluates_on_check_completion():
    """Owner request 19.11.2026 (phonemsg-01M7T38FF8K2G7RF6YERYCK5EG):
    producers trigger the automerge right after their PR opens. The
    mechanism is workflow_run on check workflows completing on producer
    branches - it runs this workflow from the default branch, so the
    guard a PR cannot change is always the one evaluating it. No
    pull_request_target: that trigger would hand PR-controlled context
    to a secrets-bearing workflow."""
    import yaml

    loaded = yaml.safe_load(WORKFLOW.read_text())
    on = loaded.get("on", loaded.get(True))  # YAML 1.1 parses the key "on" as bool
    assert "pull_request_target" not in on
    assert "pull_request" not in on
    trigger = on["workflow_run"]
    assert trigger["types"] == ["completed"]
    # Every pull_request-triggered workflow must be in the list so a
    # rename cannot silently drop the immediate path.
    missing = _pr_triggered_workflow_names() - set(trigger["workflows"])
    assert not missing, f"pull_request workflows missing from workflow_run: {missing}"
    branches = trigger["branches"]
    for prefix in (
        "permit-feed/",
        "weekly-refresh/",
        "mirror-ingest/",
        "publications/",
        "mavat-check/",
    ):
        assert f"{prefix}**" in branches


# Section: sweep robustness


def _two_producer_prs():
    return [
        {
            "number": 1,
            "title": "Weekly refresh",
            "head": {
                "repo": {"full_name": "o/r"},
                "ref": "weekly-refresh/1",
                "sha": "a" * 40,
            },
            "user": {"login": "o"},
        },
        {
            "number": 2,
            "title": "Mirror ingest",
            "head": {
                "repo": {"full_name": "o/r"},
                "ref": "mirror-ingest/2",
                "sha": "b" * 40,
            },
            "user": {"login": "o"},
        },
    ]


def _patch_sweep(monkeypatch, check):
    monkeypatch.setattr(
        data_pr_automerge, "gh_api_paginated", lambda path: _two_producer_prs()
    )
    monkeypatch.setattr(
        data_pr_automerge,
        "gh_api",
        lambda path, method="GET", payload=None: {"tree": []},
    )
    monkeypatch.setattr(data_pr_automerge, "check_pr", check)
    monkeypatch.setenv("GH_TOKEN", "test")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(
        sys, "argv", ["data_pr_automerge.py", "--repo", "o/r", "--dry-run"]
    )


def test_malformed_blob_decode_skips_one_pr_not_the_sweep(monkeypatch, capsys):
    """base64/UTF-8 decode failures are ValueErrors: one malformed file
    skips its PR instead of aborting the whole sweep (review follow-up, #1061)."""

    def check(repo, pr, base_files):
        if pr["number"] == 1:
            raise ValueError("malformed blob")
        return []

    _patch_sweep(monkeypatch, check)
    assert data_pr_automerge.main() == 0
    out = capsys.readouterr().out
    assert "PR #1: SKIP - guard error: malformed blob" in out
    assert "PR #2: eligible (dry run, not merged)" in out


def test_unexpected_error_aborts_the_sweep_fail_closed(monkeypatch):
    """TimeoutExpired/TypeError are not data-decode errors: the sweep aborts
    rather than guessing (fail closed)."""

    def check(repo, pr, base_files):
        raise TypeError("unexpected")

    _patch_sweep(monkeypatch, check)
    with pytest.raises(TypeError):
        data_pr_automerge.main()


# Section: oversized diff entries (no patch from GitHub)


def test_added_lines_computes_diff_from_two_blobs():
    assert added_lines("a\nb\n", "a\nx\nb\n") == ["x"]
    assert added_lines("a\nb\n", "b\n") == []
    assert added_lines("a\n", "a\n") == []


def _pr_stub():
    return {
        "number": 5,
        "head": {
            "repo": {"full_name": "o/r"},
            "ref": "permit-feed/2026",
            "sha": "h" * 40,
        },
        "base": {"ref": "main"},
        "user": {"login": "o"},
        "draft": False,
        "labels": [],
    }


def _patch_check_pr(monkeypatch, files_entry, head_text):
    def fake_gh_api(path, method="GET", payload=None):
        if path.endswith("/pulls/5"):
            return {"mergeable": True}
        return {
            "check_runs": [
                {"name": "ci", "status": "completed", "conclusion": "success"}
            ]
        }

    monkeypatch.setattr(data_pr_automerge, "gh_api", fake_gh_api)
    monkeypatch.setattr(
        data_pr_automerge,
        "gh_api_paginated",
        lambda path: [files_entry] if path.endswith("/files") else [],
    )
    monkeypatch.setattr(
        data_pr_automerge,
        "file_text_at_ref",
        lambda repo, filename, ref: head_text if ref == "h" * 40 else '[{"a": 1}]',
    )


def test_oversized_json_is_scanned_not_skipped(monkeypatch):
    """A file too big for a diff patch must still face the secrets/PII scan
    via the blob fallback (the 2026-11-20 02:48 UTC automerge run skipped
    data PR #1066 on exactly this, so the batch never merged)."""
    entry = {
        "filename": "data/permit_requests.json",
        "status": "modified",
        "patch": None,
    }
    head = '[{"a": 1, "mail": "x@example.com"}]'
    _patch_check_pr(monkeypatch, entry, head)
    reasons = check_pr("o/r", _pr_stub(), BASE_FILES)
    assert any("data/permit_requests.json: " in r for r in reasons)
    assert not any("no text patch" in r for r in reasons)


def test_oversized_clean_html_passes_the_scan_gate(monkeypatch):
    entry = {"filename": "docs/permits.html", "status": "modified", "patch": None}
    _patch_check_pr(monkeypatch, entry, "<html>clean</html>")
    reasons = check_pr("o/r", _pr_stub(), BASE_FILES)
    assert not any("permits.html" in r for r in reasons)


# Section: loud failure when nothing can merge


@pytest.mark.parametrize(
    "reason",
    [
        "check CI still queued",
        "no check runs at head",
        "mergeable=None",
    ],
)
def test_self_resolving_covers_waits(reason):
    assert data_pr_automerge.self_resolving(reason)


@pytest.mark.parametrize(
    "reason",
    [
        "mergeable=False",
        "CHANGES_REQUESTED review at head",
        "check site-browser = failure",
        "guard error: boom",
        "empty diff",
        "data/notes.txt: path not in the data allowlist",
    ],
)
def test_self_resolving_rejects_stuck_reasons(reason):
    assert not data_pr_automerge.self_resolving(reason)


def test_stuck_skips_reports_conflicts_when_nothing_merged():
    skipped = {7: ["mergeable=False"], 8: ["check CI still queued"]}
    assert data_pr_automerge.stuck_skips(skipped, 0) == {7: ["mergeable=False"]}


def test_stuck_skips_is_empty_when_a_pr_merged():
    skipped = {7: ["mergeable=False"]}
    assert data_pr_automerge.stuck_skips(skipped, 1) == {}


def test_stuck_skips_ignores_prs_only_waiting_on_checks():
    skipped = {7: ["check CI still queued", "mergeable=None"]}
    assert data_pr_automerge.stuck_skips(skipped, 0) == {}


# Section: bounded waits and guard-failure visibility (#1269)


def test_a_wait_past_one_cycle_is_no_longer_self_resolving():
    assert data_pr_automerge.self_resolving("no check runs at head", 5)
    assert data_pr_automerge.self_resolving("no check runs at head", 20)
    assert not data_pr_automerge.self_resolving(
        "no check runs at head", data_pr_automerge.WAIT_CYCLE_MINUTES + 1
    )
    assert not data_pr_automerge.self_resolving("mergeable=None", 240)
    assert data_pr_automerge.self_resolving(
        "check site-browser (webkit) still in_progress", 5
    )
    assert not data_pr_automerge.self_resolving(
        "check site-browser (webkit) still in_progress", 240
    )


def test_stuck_skips_reports_a_stale_wait():
    skipped = {7: ["no check runs at head"], 8: ["mergeable=None"]}
    waited = {7: 5, 8: 200}
    assert data_pr_automerge.stuck_skips(skipped, 0, waited) == {8: ["mergeable=None"]}


def test_stuck_skips_treats_an_unknown_age_as_fresh():
    skipped = {7: ["no check runs at head"]}
    assert data_pr_automerge.stuck_skips(skipped, 0, {}) == {}


def test_head_age_minutes_reads_the_commit_timestamp(monkeypatch):
    monkeypatch.setattr(
        data_pr_automerge,
        "gh_api",
        lambda path: {"commit": {"committer": {"date": "2026-12-27T10:00:00Z"}}},
    )
    now = data_pr_automerge.datetime(
        2026, 12, 27, 11, 0, tzinfo=data_pr_automerge.timezone.utc
    )
    assert data_pr_automerge.head_age_minutes("o/r", "abc", now) == 60


def test_head_age_minutes_is_none_when_the_commit_is_unreadable(monkeypatch):
    def boom(path):
        raise RuntimeError("boom")

    monkeypatch.setattr(data_pr_automerge, "gh_api", boom)
    assert data_pr_automerge.head_age_minutes("o/r", "abc") is None


def test_a_failed_audit_comment_is_recorded_as_stuck():
    # The guard passed but could not post its audit comment: nothing merged and
    # nothing recorded used to exit 0 (#1269).
    skipped = {7: ["audit comment failed: 500"]}
    assert data_pr_automerge.stuck_skips(skipped, 0, {}) == {
        7: ["audit comment failed: 500"]
    }


def test_stuck_skips_waits_while_a_check_is_in_flight():
    skipped = {
        7: [
            "check site-browser (webkit) still in_progress",
            "check gemini-review = failure",
        ]
    }
    assert data_pr_automerge.stuck_skips(skipped, 0, {7: 5}) == {}


def test_stuck_skips_reports_a_check_still_running_past_the_cycle():
    # workflow_run never fires for a check held by a required approval, a
    # runner outage or a run that never reports, so past one cycle the sweep
    # has to say so instead of sitting at "0 eligible" (#1269).
    skipped = {7: ["check site-browser (webkit) still in_progress"]}
    assert data_pr_automerge.stuck_skips(skipped, 0, {7: 600}) == {
        7: ["check site-browser (webkit) still in_progress"]
    }


def test_stuck_skips_reports_settled_failures():
    skipped = {7: ["check gemini-review = failure", "check test (3.12) = failure"]}
    assert data_pr_automerge.stuck_skips(skipped, 0, {7: 5}) == {
        7: ["check gemini-review = failure", "check test (3.12) = failure"]
    }


def test_stuck_skips_keeps_the_age_rule_for_non_check_waits():
    skipped = {7: ["mergeable=None"]}
    assert data_pr_automerge.stuck_skips(skipped, 0, {7: 600}) == {
        7: ["mergeable=None"]
    }


# Section: the full sweep of what the refresh writes (review on #1297)
#
# Every path ginot/refresh.py and ginot/page.py can put on disk, split by
# whether its CONTENT depends on the data. The data-derived ones must pass the
# allowlist; the constant and static-copy ones must not, because allowing them
# would let an unreviewed data PR change a shipped page, script or stylesheet.

REFRESH_DATA_PATHS = [
    # rendered pages, per default and non-default locale
    "docs/index.html",
    "docs/permits.html",
    "docs/permits-default.html",
    "docs/about.html",
    "docs/accessibility.html",
    "docs/email.html",
    "docs/rows.html",
    "docs/en/index.html",
    "docs/en/about.html",
    "docs/en/rows.html",
    "docs/am/index.html",
    # generated JSON and the API surface
    "docs/index.json",
    "docs/data.json",
    "docs/open.json",
    "docs/plan-points.json",
    "docs/permit-ids.json",
    "docs/permit-points.json",
    "docs/publications_active.json",
    "docs/api/v1/plans.json",
    "docs/api/v1/permits.json",
    "docs/api/v1/changes.json",
    "docs/api/v1/meta.json",
    # feed, social image and the review previews
    "docs/feed.xml",
    "docs/og.png",
    "docs/reviews/og_101-1590439.png",
    "docs/reviews/talking_points_101-1590439.html",
    # badges: the plan count, the updated stamp, the status families
    "docs/badge/plans.json",
    "docs/badge/updated.json",
    "docs/badge/status_conditions.json",
    "docs/badge/status_deposit.json",
    "docs/badge/status_review.json",
    "docs/badge/status_decision.json",
    "docs/badge/status_inproc.json",
    "docs/badge/status_approved.json",
    "docs/badge/status_other.json",
    "docs/badge/status_other_417.json",
    # outputs and the snapshot
    "out/changes.json",
    "out/ginot_hair_plans.csv",
    "out/ginot_hair_plans.xlsx",
    "snapshots/latest.json",
]

REFRESH_CONSTANT_PATHS = [
    # Written from a code constant every run, so a change here means a code
    # change and belongs in a reviewed PR, not in a data refresh.
    "docs/sources.html",
    "docs/style.css",
    # shutil.copytree(src/ginot/static, docs/): identical to main unless the
    # static source changed, which again is a code change.
    "docs/API.md",
    "docs/filter-links.js",
    "docs/plan-map.css",
    "docs/plan-map.js",
    "docs/public-api-fields.json",
    "docs/vendor/xlsx.full.min.js",
    "docs/api/v1/schema/changes.schema.json",
]


@pytest.mark.parametrize("filename", REFRESH_DATA_PATHS)
def test_every_data_derived_refresh_path_is_allowed(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is None


@pytest.mark.parametrize("filename", REFRESH_CONSTANT_PATHS)
def test_constant_and_static_refresh_paths_stay_refused(filename):
    assert path_allowed(filename, "modified", BASE_FILES) is not None
