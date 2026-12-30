"""Fail the dependency audit only on advisories we have not accepted.

Owner ruling, 2026-12-27: while the Pillow 13.0.0 advisory
(GHSA-rr9w-vmjp-9cg9 / CVE-2026-137940) has no published fix, the pip-audit
lanes must not block merges. The lanes keep their meaning for everything else:
an advisory in this list is reported as a warning, and any other advisory -
or an audit that produced no readable JSON - fails the job.

Remove the tolerated id once upstream ships a patched Pillow and the pin is
bumped; the lane then goes back to failing on every finding.
"""

import json
import sys
from pathlib import Path

# The same advisory can be reported under either identifier.
TOLERATED_ADVISORIES = frozenset({"CVE-2026-137940", "GHSA-rr9w-vmjp-9cg9"})


def shape_error(payload):
    """Why this payload is not a pip-audit report, or None when it is.

    A readable JSON that simply lacks the report shape - a changed output
    format, a truncated write, another tool's output - must fail the lane
    rather than read as "no advisories" (#1266).
    """
    dependencies = payload.get("dependencies")
    if not isinstance(dependencies, list):
        return "audit output has no dependencies list"
    for index, dependency in enumerate(dependencies):
        if not isinstance(dependency, dict):
            return f"dependency {index} is not an object"
        name = dependency.get("name")
        if not isinstance(name, str):
            return f"dependency {index} has no name"
        if not name.strip():
            return f"dependency {index} has a blank name"
        if "vulns" not in dependency:
            return f"dependency {index} has no vulns field"
        vulns = dependency["vulns"]
        if not isinstance(vulns, list):
            return f"dependency {index} has a non-list vulns field"
        for position, vuln in enumerate(vulns):
            if not isinstance(vuln, dict):
                return f"dependency {index} vuln {position} is not an object"
    return None


def advisory_ids(vuln):
    """Every identifier the advisory was reported under.

    pip-audit prints one primary id, and which one it picks is not stable
    (GHSA today, CVE tomorrow). The tolerated set names both, so an accepted
    advisory stays accepted when the auditor switches spelling (#1266).
    """
    identifiers = []
    primary = vuln.get("id")
    if isinstance(primary, str):
        identifiers.append(primary)
    aliases = vuln.get("aliases")
    if isinstance(aliases, list):
        identifiers.extend(alias for alias in aliases if isinstance(alias, str))
    return identifiers


def findings(payload):
    """(package, version, primary id, tolerated) for every reported vulnerability."""
    rows = []
    for dependency in payload.get("dependencies") or []:
        name = dependency.get("name")
        version = dependency.get("version")
        for vuln in dependency.get("vulns") or []:
            identifiers = advisory_ids(vuln)
            tolerated = any(
                identifier in TOLERATED_ADVISORIES for identifier in identifiers
            )
            rows.append(
                (name, version, identifiers[0] if identifiers else None, tolerated)
            )
    return rows


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: audit_known_advisories.py <pip-audit-json>")
        return 2
    try:
        payload = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read the audit output: {exc}")
        return 1
    if not isinstance(payload, dict):
        print("audit output is not a JSON object")
        return 1
    problem = shape_error(payload)
    if problem:
        print(f"audit output is not a pip-audit report: {problem}")
        return 1
    found = findings(payload)
    unexpected = [row for row in found if not row[3]]
    for name, version, advisory, tolerated in sorted(found, key=str):
        level = "warning" if tolerated else "error"
        print(f"::{level} title=Dependency audit::{name} {version} {advisory}")
    if unexpected:
        print(f"advisories outside the tolerated set: {unexpected}")
        return 1
    if not found:
        print("no advisories reported")
    return 0


if __name__ == "__main__":
    sys.exit(main())
