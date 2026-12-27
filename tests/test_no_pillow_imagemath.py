"""Keep repo code off Pillow ImageMath (CVE-2026-137940).

Ruff blocks normal Python imports. This independent guard also checks named
references in executable files, including CI commands and notebook code cells.
Neither runs any image expressions; the installed package is still audited.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CODE_SUFFIXES = {
    ".bash",
    ".cjs",
    ".html",
    ".ipynb",
    ".js",
    ".mjs",
    ".ps1",
    ".py",
    ".pyi",
    ".sh",
    ".toml",
    ".ts",
    ".yaml",
    ".yml",
}
MODULE_NAME = re.compile(r"\bImageMath\b", re.IGNORECASE)


def code_lines(path: Path, text: str) -> list[str]:
    if path.suffix != ".ipynb":
        return text.splitlines()
    lines = []
    for cell in json.loads(text)["cells"]:
        if cell["cell_type"] == "code":
            lines.extend("".join(cell["source"]).splitlines())
    return lines


def references(path: Path, text: str) -> list[int]:
    return [
        number
        for number, line in enumerate(code_lines(path, text), start=1)
        if MODULE_NAME.search(line)
    ]


@pytest.mark.parametrize(
    ("filename", "text"),
    [
        ("preview.py", "from PIL import Image, ImageMath as math_module"),
        ("preview.py", "import PIL.ImageMath"),
        ("preview.py", "import PIL as pillow\npillow.ImageMath"),
        ("preview.py", 'import_module("PIL.ImageMath")'),
        ("preview.py", 'getattr(pillow, "ImageMath")'),
        ("ci.yml", 'run: python -c "import PIL.ImageMath"'),
        ("ci.sh", 'python -c "from PIL import ImageMath"'),
        (
            "example.ipynb",
            json.dumps(
                {"cells": [{"cell_type": "code", "source": ["import PIL.ImageMath"]}]}
            ),
        ),
    ],
)
def test_guard_rejects_named_references(filename, text):
    assert references(Path(filename), text)


def test_guard_allows_existing_pillow_image_operations():
    assert not references(
        Path("preview.py"), "from PIL import Image, ImageDraw, ImageFont"
    )


def test_tracked_code_has_no_imagemath_reference():
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=REPO)
    names = tracked.decode().split("\0")
    assert "src/ginot/preview.py" in names, "Run the guard in a repository checkout"
    offenders = []
    for name in names:
        path = REPO / name
        # The linter config and this test name the forbidden API by design.
        if name == "ruff.toml" or path == Path(__file__).resolve():
            continue
        if path.suffix not in CODE_SUFFIXES:
            continue
        matches = references(path, path.read_text(encoding="utf-8"))
        offenders.extend(f"{name}:{line}" for line in matches)
    assert not offenders, "Forbidden Pillow API reference(s): " + ", ".join(offenders)
