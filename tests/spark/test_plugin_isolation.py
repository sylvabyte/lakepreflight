"""Runs through the `notebook` fixture do not see each other's temp views, widget values
or exit_value, whether they are in two tests or in one."""

import pytest

pytestmark = pytest.mark.spark

# The inner tests are what a user would write. Each first checks that its own run did
# leave a view, a widget value and an exit value, then that the next run sees none of them.
INNER = """
from pathlib import Path

import pytest
from pyspark.errors import AnalysisException

from lakepreflight.errors import WidgetError
from lakepreflight.session import shared_session

SEPARATOR = "\\n# COMMAND ----------\\n\\n"
STARTED = []


def write(folder: Path, name: str, *cells: str) -> Path:
    path = folder / name
    path.write_text("# Databricks notebook source\\n" + SEPARATOR.join(cells) + "\\n")
    return path


def leave_things_behind(notebook):
    path = write(
        notebook.tmp_path,
        "leaves.py",
        'dbutils.widgets.text("store", "north")\\nstore = dbutils.widgets.get("store")',
        'spark.range(2).createOrReplaceTempView("left_behind")',
        'dbutils.notebook.exit("done")',
    )
    result = notebook.run(path, widgets={"store": "south"})
    assert result["store"] == "south"
    assert result.table("left_behind").count() == 2
    assert result.exit_value == "done"


def check_nothing_is_seen(notebook):
    path = write(
        notebook.tmp_path,
        "looks.py",
        "views = [table.name for table in spark.catalog.listTables()]",
        "widgets = dbutils.widgets.getAll()",
    )
    result = notebook.run(path)
    assert "left_behind" not in result["views"]
    assert result["widgets"] == {}
    assert result.exit_value is None
    with pytest.raises(AnalysisException):
        result.table("left_behind")
    reads_widget = write(notebook.tmp_path, "reads.py", 'dbutils.widgets.get("store")')
    with pytest.raises(WidgetError, match="'store' does not exist"):
        notebook.run(reads_widget)


def test_first_leaves_things_behind(notebook):
    leave_things_behind(notebook)
    STARTED.append(shared_session())


def test_second_sees_nothing_from_the_first(notebook):
    check_nothing_is_seen(notebook)


def test_two_runs_in_one_test_see_nothing_from_each_other(notebook):
    leave_things_behind(notebook)
    check_nothing_is_seen(notebook)


def test_the_shared_session_is_never_stopped():
    assert shared_session() is STARTED[0]
    assert STARTED[0].sparkContext._jsc is not None
"""

LEAK = """

def test_leaks_a_table(notebook):
    path = write(
        notebook.tmp_path,
        "table.py",
        'spark.sql("CREATE TABLE left_behind USING parquet AS SELECT 1 AS n")',
    )
    notebook.run(path)


def test_after_the_leak(notebook):
    check_nothing_is_seen(notebook)
"""


# A new process for each inner run: pytester's in-process mode reloads PySpark modules
# between runs, which changes how Spark's errors are raised.


def test_runs_through_the_fixture_stay_separate(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(test_inner=INNER)
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=4)


# Misuse


def test_a_leak_between_two_tests_would_fail(pytester: pytest.Pytester) -> None:
    # The same checks, after a test that leaves a table, which every session can see.
    pytester.makepyfile(test_inner=INNER + LEAK)
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=5, failed=1)
    result.stdout.fnmatch_lines(["FAILED test_inner.py::test_after_the_leak*"])
