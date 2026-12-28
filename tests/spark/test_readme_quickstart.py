"""The README's quick start, run exactly as written.

Each file the quick start shows comes after a line that starts with its name and ends
with a colon, such as `tests/data/orders.csv`, invented data:, so the test can rebuild the
project from the README and run pytest in it. If the README changes, this test runs the
new text.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.spark

README = Path(__file__).resolve().parents[2] / "README.md"
SHOWN_FILE = re.compile(r"^`([^`]+)`(?:,[^\n]*)?:\n+```[\w-]*\n(.*?)^```", re.MULTILINE | re.DOTALL)
EXPECTED = {
    "pyproject.toml",
    "notebooks/daily_sales.py",
    "tests/data/orders.csv",
    "tests/test_daily_sales.py",
}


def quick_start_files() -> dict[str, str]:
    text = README.read_text(encoding="utf-8")
    part = re.split(r"^## +", text, flags=re.MULTILINE)
    quick_start = [p for p in part if p.startswith("Quick start")]
    assert len(quick_start) == 1, "the README needs one '## Quick start' section"
    return dict(SHOWN_FILE.findall(quick_start[0]))


def run_quick_start(pytester: pytest.Pytester, files: dict[str, str]) -> pytest.RunResult:
    # The project sits in a folder of its own, because pytester puts the inner run's
    # tmp_path in its own folder, and writes inside the project are refused.
    project = pytester.mkdir("project")
    for name, content in files.items():
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(content)
    # A new process: pytester's in-process mode reloads PySpark modules between runs.
    return pytester.runpytest_subprocess("project")


def test_the_quick_start_shows_every_file_of_the_project() -> None:
    assert set(quick_start_files()) == EXPECTED


def test_the_quick_start_passes_as_written(pytester: pytest.Pytester) -> None:
    result = run_quick_start(pytester, quick_start_files())
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines([f"rootdir: {pytester.path / 'project'}*"])


# Misuse


def test_a_bug_in_the_quick_start_notebook_fails_readably(pytester: pytest.Pytester) -> None:
    files = quick_start_files()
    notebook = files["notebooks/daily_sales.py"]
    files["notebooks/daily_sales.py"] = notebook.replace("SUM(qty * price)", "SUM(price)")
    assert files["notebooks/daily_sales.py"] != notebook
    result = run_quick_start(pytester, files)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*row where store='NORTH': total is 9.5, expected 14.5"])


def test_the_quick_start_turns_lakepreflight_warnings_into_errors(
    pytester: pytest.Pytester,
) -> None:
    files = quick_start_files()
    test = files["tests/test_daily_sales.py"]
    files["tests/test_daily_sales.py"] = test.replace(
        '"run_date": "2026-12-01"', '"run_date": "2026-12-01", "store": "NORTH"'
    )
    assert files["tests/test_daily_sales.py"] != test
    result = run_quick_start(pytester, files)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*LakePreflightWarning*store*"])
