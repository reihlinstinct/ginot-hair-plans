"""Source-free tests for the tolerated-advisory audit wrapper (#125)."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "audit_known_advisories", ROOT / "scripts/ci/audit_known_advisories.py"
)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def payload(*vulns):
    return {
        "dependencies": [
            {
                "name": name,
                "version": version,
                "vulns": [{"id": advisory} for advisory in advisories],
            }
            for name, version, advisories in vulns
        ]
    }


def write(tmp_path, data):
    path = tmp_path / "audit.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("advisory", ["CVE-2026-137940", "GHSA-rr9w-vmjp-9cg9"])
def test_tolerated_pillow_advisory_does_not_fail_the_lane(advisory, tmp_path, capsys):
    path = write(tmp_path, payload(("pillow", "13.0.0", [advisory])))
    assert audit.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "::warning" in out and advisory in out


def test_any_other_advisory_still_fails_the_lane(tmp_path, capsys):
    path = write(
        tmp_path,
        payload(
            ("pillow", "13.0.0", ["CVE-2026-137940"]),
            ("requests", "2.0.0", ["CVE-2026-999999"]),
        ),
    )
    assert audit.main([str(path)]) == 1
    out = capsys.readouterr().out
    assert "::error" in out and "CVE-2026-999999" in out


def test_clean_audit_passes(tmp_path, capsys):
    path = write(
        tmp_path,
        {"dependencies": [{"name": "pillow", "version": "13.0.0", "vulns": []}]},
    )
    assert audit.main([str(path)]) == 0
    assert "no advisories reported" in capsys.readouterr().out


def test_missing_or_unreadable_output_is_not_tolerated(tmp_path):
    assert audit.main([str(tmp_path / "absent.json")]) != 0
    broken = tmp_path / "broken.json"
    broken.write_text("not json", encoding="utf-8")
    assert audit.main([str(broken)]) != 0


def test_usage_error_is_distinct(tmp_path):
    assert audit.main([]) == 2


def test_workflow_tolerates_only_the_classified_lane():
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    job = workflow["jobs"]["pip-audit"]
    steps = job["steps"]
    audit_step = next(
        step for step in steps if "pip-audit --strict" in step.get("run", "")
    )
    classifier = next(
        step for step in steps if "audit_known_advisories.py" in step.get("run", "")
    )
    assert audit_step["continue-on-error"] is True
    assert "--format json" in audit_step["run"]
    assert "continue-on-error" not in classifier
    assert steps.index(classifier) > steps.index(audit_step)
    assert "pip-audit" in workflow["jobs"]["summary"]["needs"]


def test_payload_without_dependencies_fails_closed(tmp_path, capsys):
    # A changed or truncated shape must not read as "no advisories" (#1266).
    path = write(tmp_path, {"metadata": {"tool": "other"}})
    assert audit.main([str(path)]) == 1
    assert "not a pip-audit report" in capsys.readouterr().out


def test_dependency_entry_without_a_name_fails_closed(tmp_path, capsys):
    path = write(tmp_path, {"dependencies": [{"version": "1.0", "vulns": []}]})
    assert audit.main([str(path)]) == 1
    assert "has no name" in capsys.readouterr().out


def test_dependency_entry_with_a_blank_name_fails_closed(tmp_path, capsys):
    # An empty name satisfies isinstance(str) but names nothing (#1278).
    path = write(tmp_path, {"dependencies": [{"name": "  ", "vulns": []}]})
    assert audit.main([str(path)]) == 1
    assert "blank name" in capsys.readouterr().out


def test_dependency_entry_without_a_vulns_field_fails_closed(tmp_path, capsys):
    # A missing key is a truncated or changed shape, not "no advisories" (#1278).
    path = write(tmp_path, {"dependencies": [{"name": "pillow", "version": "1.0"}]})
    assert audit.main([str(path)]) == 1
    assert "has no vulns field" in capsys.readouterr().out


def test_non_list_vulns_fails_closed(tmp_path, capsys):
    path = write(tmp_path, {"dependencies": [{"name": "pillow", "vulns": {}}]})
    assert audit.main([str(path)]) == 1
    assert "non-list vulns" in capsys.readouterr().out


def test_tolerated_advisory_is_matched_through_an_alias(tmp_path, capsys):
    # pip-audit may print a third-party id and carry the accepted one in aliases (#1266).
    data = {
        "dependencies": [
            {
                "name": "pillow",
                "version": "13.0.0",
                "vulns": [
                    {"id": "PYSEC-2026-9999", "aliases": ["GHSA-rr9w-vmjp-9cg9"]}
                ],
            }
        ]
    }
    path = write(tmp_path, data)
    assert audit.main([str(path)]) == 0
    assert "::warning" in capsys.readouterr().out


def test_untolerated_advisory_with_aliases_still_fails(tmp_path, capsys):
    data = {
        "dependencies": [
            {
                "name": "requests",
                "version": "2.0.0",
                "vulns": [{"id": "PYSEC-2026-1", "aliases": ["CVE-2026-999999"]}],
            }
        ]
    }
    path = write(tmp_path, data)
    assert audit.main([str(path)]) == 1
    assert "::error" in capsys.readouterr().out
