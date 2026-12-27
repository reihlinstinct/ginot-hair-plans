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


def findings(payload):
    """(package, version, advisory id) for every reported vulnerability."""
    rows = []
    for dependency in payload.get("dependencies") or []:
        name = dependency.get("name")
        version = dependency.get("version")
        for vuln in dependency.get("vulns") or []:
            rows.append((name, version, vuln.get("id")))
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
    found = findings(payload)
    unexpected = [row for row in found if row[2] not in TOLERATED_ADVISORIES]
    for name, version, advisory in sorted(found, key=str):
        level = "warning" if advisory in TOLERATED_ADVISORIES else "error"
        print(f"::{level} title=Dependency audit::{name} {version} {advisory}")
    if unexpected:
        print(f"advisories outside the tolerated set: {unexpected}")
        return 1
    if not found:
        print("no advisories reported")
    return 0


if __name__ == "__main__":
    sys.exit(main())
