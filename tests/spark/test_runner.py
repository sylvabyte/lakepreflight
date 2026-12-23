import traceback
from pathlib import Path

import pytest
from pyspark.sql import SparkSession

from lakepreflight.errors import NotebookFormatError, UnsupportedFeatureError, WidgetError
from lakepreflight.runner import RunResult, run_notebook
from lakepreflight.session import shared_session

pytestmark = pytest.mark.spark

HEADER = "# Databricks notebook source\n"
SEPARATOR = "\n# COMMAND ----------\n\n"


def write_notebook(folder: Path, *cells: str, name: str = "notebook.py") -> Path:
    path = folder / name
    path.write_text(HEADER + SEPARATOR.join(cells) + "\n", encoding="utf-8")
    return path


def run(folder: Path, *cells: str, **kwargs: object) -> RunResult:
    return run_notebook(write_notebook(folder, *cells), project=folder, **kwargs)  # type: ignore[arg-type]


def notebook_line(error: pytest.ExceptionInfo[BaseException]) -> tuple[str, int | None]:
    """The file and line of the deepest traceback entry, counting lines from 1."""
    entry = traceback.extract_tb(error.tb)[-1]
    return Path(entry.filename).name, entry.lineno


# Python cells


def test_cells_share_one_namespace(tmp_path: Path) -> None:
    result = run(tmp_path, "total = 2", "total = total * 3")
    assert result["total"] == 6


def test_notebook_sees_spark_and_dbutils(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        'run_date = dbutils.widgets.get("run_date")',
        "rows = spark.range(3).count()",
        widgets={"run_date": "2026-12-01"},
    )
    assert result["run_date"] == "2026-12-01"
    assert result["rows"] == 3


def test_each_run_gets_its_own_spark_session(tmp_path: Path) -> None:
    result = run(tmp_path, "pass")
    assert isinstance(result["spark"], SparkSession)
    assert result["spark"] is not shared_session(project=tmp_path)


def test_display_and_display_html_only_record_what_they_are_given(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        'display("first")\ndisplay([1, 2])',
        'displayHTML("<b>done</b>")',
    )
    assert result.displays == ["first", [1, 2]]
    assert result.html == ["<b>done</b>"]


def test_notebook_exit_stops_the_run_and_gives_the_value(tmp_path: Path) -> None:
    result = run(tmp_path, "before = 1", 'dbutils.notebook.exit("ok")\nafter = 1', "later = 1")
    assert result.exit_value == "ok"
    assert result["before"] == 1
    with pytest.raises(KeyError):
        result["after"]
    with pytest.raises(KeyError):
        result["later"]


def test_exit_value_is_none_when_the_notebook_does_not_exit(tmp_path: Path) -> None:
    assert run(tmp_path, "pass").exit_value is None


def test_markdown_cells_are_skipped(tmp_path: Path) -> None:
    result = run(tmp_path, "# MAGIC %md\n# MAGIC # Title", "value = 1")
    assert result["value"] == 1


# Misuse


def test_error_in_a_cell_points_at_the_notebook_line(tmp_path: Path) -> None:
    # Line 1 is the header and line 3 the separator, so the failing line is line 6.
    with pytest.raises(ZeroDivisionError) as error:
        run(tmp_path, "a = 1", "b = 2\nc = 1 / 0")
    assert notebook_line(error) == ("notebook.py", 6)


def test_error_in_a_python_magic_cell_points_at_the_notebook_line(tmp_path: Path) -> None:
    with pytest.raises(NameError) as error:
        run(tmp_path, "# MAGIC %python\n# MAGIC x = 1\n# MAGIC y = missing")
    assert notebook_line(error) == ("notebook.py", 4)


def test_errors_from_dbutils_point_at_the_notebook_line(tmp_path: Path) -> None:
    with pytest.raises(WidgetError) as error:
        run(tmp_path, "x = 1", 'dbutils.widgets.get("run_date")')
    assert notebook_line(error)[0] != "notebook.py"  # raised inside dbutils...
    lines = [(Path(e.filename).name, e.lineno) for e in traceback.extract_tb(error.tb)]
    assert ("notebook.py", 5) in lines  # ...called from line 5 of the notebook


def test_cells_after_an_error_do_not_run(tmp_path: Path) -> None:
    folder = tmp_path / "marks"
    folder.mkdir()
    with pytest.raises(RuntimeError):
        run(tmp_path, "raise RuntimeError('stop')", f"open({str(folder / 'ran')!r}, 'w')")
    assert not (folder / "ran").exists()


def test_missing_variable_is_an_error_that_lists_what_exists(tmp_path: Path) -> None:
    result = run(tmp_path, "total = 1")
    with pytest.raises(KeyError, match=r"'totl'.*'total'"):
        result["totl"]


def test_file_that_is_not_a_notebook_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "script.py"
    path.write_text("print('hello')\n")
    with pytest.raises(NotebookFormatError):
        run_notebook(path, project=tmp_path)


def test_unsupported_magic_is_an_error_before_any_cell_runs(tmp_path: Path) -> None:
    folder = tmp_path / "marks"
    folder.mkdir()
    with pytest.raises(UnsupportedFeatureError, match="line 5"):
        run(tmp_path, f"open({str(folder / 'ran')!r}, 'w')", "# MAGIC %sh ls")
    assert not (folder / "ran").exists()
