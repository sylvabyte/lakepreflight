"""The test a user writes, as the README shows it, run by pytest in a project of its own.

The project has the daily sales notebook, its orders and the test, and no conftest.py:
the `notebook` fixture comes from the installed plugin. pytest runs from outside the
project, so relative paths must start from pytest's root folder, not from where pytest
was started. Warnings from LakePreflight count as errors, so the run must give none.
"""

from pathlib import Path

import pytest

pytestmark = pytest.mark.spark

NOTEBOOK = Path(__file__).parent / "notebooks" / "daily_sales.py"

ORDERS = """\
store,qty,price
north,2,5.0
north,1,4.5
south,3,2.0
"""

TEST = """\
from lakepreflight import assert_df_equal

def test_daily_sales(notebook):
    result = notebook.run(
        "notebooks/daily_sales.py",
        widgets={"run_date": "2026-12-01"},
        secrets={"demo": {"api_key": "x"}},
        paths={
            "abfss://raw@acct.dfs.core.windows.net/orders": "tests/data/orders.csv",
            "abfss://gold@acct.dfs.core.windows.net": notebook.tmp_path / "gold",
        },
    )
    assert result.exit_value == "ok"
    assert_df_equal(
        result["sales"],
        [{"store": "NORTH", "total": 14.5}, {"store": "SOUTH", "total": 6.0}],
        columns=["store", "total"],
    )
"""


def run_example(pytester: pytest.Pytester, notebook: str) -> pytest.RunResult:
    # The project sits in a folder of its own, because pytester puts the inner run's
    # tmp_path in its own folder, and writes inside the project are refused.
    project = pytester.mkdir("project")
    (project / "pyproject.toml").write_text("[tool.pytest.ini_options]\n")
    (project / "notebooks").mkdir()
    (project / "notebooks" / "daily_sales.py").write_text(notebook)
    (project / "tests" / "data").mkdir(parents=True)
    (project / "tests" / "data" / "orders.csv").write_text(ORDERS)
    (project / "tests" / "test_daily_sales.py").write_text(TEST)
    # A new process: pytester's in-process mode reloads PySpark modules between runs.
    return pytester.runpytest_subprocess(
        "project", "-W", "error::lakepreflight.errors.LakePreflightWarning"
    )


def test_the_section_6_example_passes(pytester: pytest.Pytester) -> None:
    result = run_example(pytester, NOTEBOOK.read_text())
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines([f"rootdir: {pytester.path / 'project'}*"])
    # The gold write went to the test's own temp folder, outside the project.
    gold = pytester.path / "runpytest-0" / "test_daily_sales0" / "gold"
    assert (gold / "daily_sales" / "_SUCCESS").is_file()
    assert not (pytester.path / "project" / "gold").exists()


# Misuse


def test_a_bug_in_the_notebook_fails_with_a_readable_difference(
    pytester: pytest.Pytester,
) -> None:
    buggy = NOTEBOOK.read_text().replace("SUM(qty * price)", "SUM(price)")
    assert buggy != NOTEBOOK.read_text()
    result = run_example(pytester, buggy)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(
        [
            "*AssertionError: DataFrames differ: 2 rows in actual do not match, "
            "and 2 expected rows are missing.*",
            "*row where store='NORTH': total is 9.5, expected 14.5",
            "*row where store='SOUTH': total is 2.0, expected 6.0",
        ]
    )
    result.stdout.fnmatch_lines(["*tests/test_daily_sales.py:14: AssertionError"])
