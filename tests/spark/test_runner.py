import traceback
import warnings
from collections.abc import Iterator
from pathlib import Path

import pytest
from py4j.protocol import Py4JJavaError
from pyspark.errors import AnalysisException
from pyspark.sql import SparkSession
from pyspark.sql.readwriter import DataFrameReader, DataFrameWriter

from lakepreflight.errors import (
    LakePreflightWarning,
    NotebookFormatError,
    PathMappingError,
    UnsupportedFeatureError,
    WidgetError,
)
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


@pytest.fixture
def elsewhere(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run the test from a folder other than the notebook's, as pytest usually does."""
    folder = tmp_path / "elsewhere"
    folder.mkdir()
    monkeypatch.chdir(folder)
    return folder


def notebook_in_its_folder(tmp_path: Path, *cells: str) -> Path:
    folder = tmp_path / "notebooks"
    folder.mkdir()
    (folder / "config.json").write_text('{"store": "north"}', encoding="utf-8")
    return write_notebook(folder, *cells)


# Contract: paths_relative, checked on Databricks on 2026-12-26. Python's open() reads a
# relative path from the notebook's folder there, so the run happens in that folder here.
def test_open_with_a_relative_path_reads_next_to_the_notebook(
    tmp_path: Path, elsewhere: Path
) -> None:
    notebook = notebook_in_its_folder(
        tmp_path, "import json, os\nconfig = json.load(open('config.json'))\nhere = os.getcwd()"
    )
    result = run_notebook(notebook, project=tmp_path)
    assert result["config"] == {"store": "north"}
    assert Path(result["here"]) == notebook.parent.resolve()


@pytest.mark.parametrize(
    "code",
    ["pass", "raise ValueError('stopped')", 'dbutils.notebook.exit("ok")'],
    ids=["finished", "failed", "exited"],
)
def test_the_folder_is_put_back_after_the_run(tmp_path: Path, elsewhere: Path, code: str) -> None:
    notebook = notebook_in_its_folder(tmp_path, code)
    try:
        run_notebook(notebook, project=tmp_path)
    except ValueError:
        pass
    assert Path.cwd() == elsewhere.resolve()


def test_traceback_names_the_notebook_by_its_full_path_when_given_a_relative_one(
    tmp_path: Path, elsewhere: Path
) -> None:
    notebook = notebook_in_its_folder(elsewhere, "x = 1", "raise ValueError('stopped')")
    with pytest.raises(ValueError) as caught:
        run_notebook("notebooks/notebook.py", project=tmp_path)
    entry = traceback.extract_tb(caught.tb)[-1]
    assert Path(entry.filename) == notebook.resolve()
    assert entry.line == "raise ValueError('stopped')"


def test_relative_open_does_not_read_from_where_pytest_runs(
    tmp_path: Path, elsewhere: Path
) -> None:
    (elsewhere / "only_here.txt").write_text("wrong folder", encoding="utf-8")
    notebook = notebook_in_its_folder(tmp_path, "open('only_here.txt').read()")
    with pytest.raises(FileNotFoundError, match="only_here.txt"):
        run_notebook(notebook, project=tmp_path)


# Contract: exit_caught_by_except, checked on Databricks on 2026-12-25. On Databricks nothing
# catches the exit. Here a bare `except:` or `except BaseException` does, so the run goes on.
# This difference is kept and documented in tests/contract/README.md.
@pytest.mark.parametrize("handler", ["except:", "except BaseException:"])
def test_catch_all_handler_catches_the_exit_unlike_on_databricks(
    tmp_path: Path, handler: str
) -> None:
    code = f'try:\n    dbutils.notebook.exit("ok")\n{handler}\n    caught = True'
    result = run(tmp_path, code, "later = 1")
    assert result["caught"] is True
    assert result["later"] == 1
    assert result.exit_value is None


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


# Contract: pip_code_after_install, checked on Databricks on 2026-12-25.
def test_code_after_pip_in_the_same_cell_runs_and_keeps_its_line(tmp_path: Path) -> None:
    pip_cell = "# MAGIC %pip install demo-package\n# MAGIC ran = 'yes'\n# MAGIC raise ValueError"
    with pytest.warns(UserWarning, match="%pip was skipped"):
        with pytest.raises(ValueError) as caught:
            run(tmp_path, pip_cell)
    assert notebook_line(caught) == ("notebook.py", 4)


# Contract: pip_code_after_restart, checked on Databricks on 2026-12-25. After the cell
# that calls restartPython(), every earlier variable is gone.
def test_restart_python_clears_variables_after_its_cell(tmp_path: Path) -> None:
    with pytest.warns(UserWarning, match="restartPython"):
        result = run(
            tmp_path,
            "import json\nbefore = 1",
            "dbutils.library.restartPython()\nafter = 2",
            "kept = sorted(name for name in globals() if not name.startswith('__'))\ndisplay(1)",
        )
    assert result["kept"] == ["dbutils", "display", "displayHTML", "spark"]
    assert result.displays == [1]
    with pytest.raises(KeyError):
        result["before"]


def test_variable_from_before_restart_python_is_an_error(tmp_path: Path) -> None:
    with pytest.warns(UserWarning, match="restartPython"):
        with pytest.raises(NameError, match="before") as caught:
            run(tmp_path, "before = 1", "dbutils.library.restartPython()", "print(before)")
    assert notebook_line(caught) == ("notebook.py", 8)


PIP_AND_RESTART = "# MAGIC %pip install demo-package\n# MAGIC dbutils.library.restartPython()"


# Contract: pip_variables_set_after_restart, checked on Databricks on 2026-12-26. A
# restartPython() in a %pip cell restarts Python too, so earlier variables are gone.
def test_restart_python_inside_a_pip_cell_clears_variables(tmp_path: Path) -> None:
    with pytest.warns(UserWarning) as caught:
        result = run(tmp_path, "before = 1", PIP_AND_RESTART, "after = 2")
    messages = [str(warning.message) for warning in caught]
    assert any("%pip was skipped" in message for message in messages)
    assert any("restartPython" in message for message in messages)
    assert result["after"] == 2
    with pytest.raises(KeyError):
        result["before"]


def test_variable_from_before_a_pip_cell_restart_is_an_error(tmp_path: Path) -> None:
    with pytest.warns(UserWarning, match="%pip was skipped|restartPython"):
        with pytest.raises(NameError, match="before") as caught:
            run(tmp_path, "before = 1", PIP_AND_RESTART, "print(before)")
    assert notebook_line(caught) == ("notebook.py", 9)


# SQL cells


def sql(*lines: str) -> str:
    return "\n".join(["# MAGIC %sql", *(f"# MAGIC {line}" for line in lines)])


def test_sql_cell_runs_through_spark_and_keeps_the_last_result(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        sql("SELECT 1 AS first;", "SELECT 2 AS second"),
        "value = _sqldf.collect()[0][0]",
    )
    assert result["value"] == 2
    assert result["_sqldf"].columns == ["second"]


# Contract: sql_sqldf, checked on Databricks on 2026-12-25. Only a cell whose last
# statement returns columns sets _sqldf.
def test_sqldf_is_kept_after_a_cell_that_only_creates_a_view(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        sql("SELECT 'query' AS marker"),
        sql("CREATE OR REPLACE TEMP VIEW numbers AS SELECT 1 AS x"),
    )
    assert result["_sqldf"].collect()[0].marker == "query"


def test_sqldf_is_kept_after_a_cell_that_ends_with_a_view(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        sql("SELECT 'earlier cell' AS marker"),
        sql("SELECT 'same cell' AS marker;", "CREATE TEMP VIEW numbers AS SELECT 1 AS x"),
    )
    assert result["_sqldf"].collect()[0].marker == "earlier cell"
    assert result.table("numbers").collect()[0].x == 1


def test_sqldf_is_not_set_when_no_sql_cell_returns_columns(tmp_path: Path) -> None:
    result = run(tmp_path, sql("CREATE OR REPLACE TEMP VIEW numbers AS SELECT 1 AS x"))
    with pytest.raises(KeyError, match="no variable '_sqldf'"):
        result["_sqldf"]


@pytest.fixture
def insert_table(tmp_path: Path) -> Iterator[str]:
    """A table for INSERT, dropped afterwards: tables, unlike temp views, outlive a run."""
    name = "lakepreflight_insert_check"
    yield name
    shared_session(project=tmp_path).sql(f"DROP TABLE IF EXISTS {name}")


def make_table(name: str) -> str:
    return f'spark.sql("CREATE TABLE {name} (x INT) USING parquet")'


# Contract: sql_sqldf_other_statements, checked on Databricks on 2026-12-26. After an INSERT,
# _sqldf holds num_affected_rows and num_inserted_rows, which local Spark does not give.
@pytest.mark.parametrize("use", ["_sqldf.collect()", "_sqldf.columns", "_sqldf['x']"])
def test_sqldf_after_insert_is_an_error_when_used(
    tmp_path: Path, insert_table: str, use: str
) -> None:
    insert = sql("-- two rows", f"INSERT INTO {insert_table} VALUES (1), (2)")
    with pytest.raises(UnsupportedFeatureError) as caught:
        run(tmp_path, make_table(insert_table), sql("SELECT 'earlier' AS marker"), insert, use)
    message = str(caught.value)
    assert "notebook.py, line 11" in message  # the INSERT, after its comment
    assert "num_affected_rows" in message
    assert "COUNT(*)" in message


def test_sqldf_after_insert_is_an_error_when_the_test_uses_it(
    tmp_path: Path, insert_table: str
) -> None:
    result = run(tmp_path, make_table(insert_table), sql(f"INSERT INTO {insert_table} VALUES (1)"))
    with pytest.raises(UnsupportedFeatureError, match="INSERT"):
        result["_sqldf"].count()


def test_insert_without_using_sqldf_runs(tmp_path: Path, insert_table: str) -> None:
    result = run(
        tmp_path,
        make_table(insert_table),
        sql(f"INSERT INTO {insert_table} VALUES (1), (2)"),
        f'rows = spark.table("{insert_table}").count()',
    )
    assert result["rows"] == 2


def test_sqldf_is_set_when_a_query_follows_an_insert(tmp_path: Path, insert_table: str) -> None:
    result = run(
        tmp_path,
        make_table(insert_table),
        sql(f"INSERT INTO {insert_table} VALUES (1);", "SELECT 'after insert' AS marker"),
    )
    assert result["_sqldf"].collect()[0].marker == "after insert"


def test_python_and_sql_cells_share_temp_views(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        'spark.createDataFrame([("north", 2), ("south", 3)], ["store", "qty"])'
        '.createOrReplaceTempView("orders")',
        sql("CREATE OR REPLACE TEMP VIEW totals AS", "SELECT SUM(qty) AS qty FROM orders"),
        'total = spark.table("totals").collect()[0].qty',
    )
    assert result["total"] == 5


def test_table_reads_a_temp_view_the_notebook_left_behind(tmp_path: Path) -> None:
    result = run(tmp_path, sql("CREATE TEMP VIEW answer AS SELECT 42 AS value"))
    assert result.table("answer").collect()[0].value == 42


def test_table_reads_from_the_run_even_if_the_notebook_replaced_spark(tmp_path: Path) -> None:
    result = run(tmp_path, 'spark.range(1).createTempView("one")', "spark = None")
    assert result.table("one").count() == 1


def test_temp_views_of_one_run_are_not_seen_by_another(tmp_path: Path) -> None:
    first = run(tmp_path, sql("CREATE TEMP VIEW only_first AS SELECT 1 AS value"))
    second = run(tmp_path, "pass")
    assert first.table("only_first").count() == 1
    with pytest.raises(AnalysisException):
        second.table("only_first")


# Misuse


def test_failing_sql_statement_gives_its_notebook_line(tmp_path: Path) -> None:
    # Line 2 is the magic and line 4 is blank, so the second statement starts on line 5.
    with pytest.raises(AnalysisException) as error:
        run(tmp_path, sql("SELECT 1;", "", "SELECT * FROM missing_table"))
    assert any("notebook.py, line 5" in note for note in error.value.__notes__)


def test_sql_that_is_not_valid_gives_its_notebook_line(tmp_path: Path) -> None:
    with pytest.raises(AnalysisException, match="notebook.py, line 6"):
        run(tmp_path, "x = 1", sql("SELEC 1"))


def test_missing_temp_view_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(AnalysisException):
        run(tmp_path, "pass").table("missing_view")


# Paths

REPO = Path(__file__).resolve().parents[2]  # on Maintainer A's WSL2 laptop, under /mnt/c/
RAW = "abfss://raw@acct.dfs.core.windows.net"
GOLD = "abfss://gold@acct.dfs.core.windows.net"
OTHER = "abfss://other@acct.dfs.core.windows.net"
PATCHED = [
    (DataFrameReader, "csv"),
    (DataFrameReader, "load"),
    (DataFrameWriter, "parquet"),
    (DataFrameWriter, "save"),
    (SparkSession, "sql"),
]


def originals() -> list[object]:
    return [cls.__dict__.get(name) for cls, name in PATCHED]


def lines_in_traceback(error: pytest.ExceptionInfo[BaseException]) -> list[tuple[str, int | None]]:
    return [(Path(e.filename).name, e.lineno) for e in traceback.extract_tb(error.tb)]


def test_spark_and_dbutils_use_the_same_mapped_paths(tmp_path: Path) -> None:
    # The real repository is the project, so on WSL2 this also covers a project under /mnt/c/.
    path = write_notebook(
        tmp_path,
        f'orders = spark.read.csv("{RAW}/orders.csv", header=True, inferSchema=True)',
        f'orders.write.parquet("{GOLD}/orders")\nfiles = dbutils.fs.ls("{GOLD}/orders")',
        f'copied = spark.read.parquet("{GOLD}/orders").count()',
    )
    out = tmp_path / "out"
    result = run_notebook(
        path, project=REPO, paths={RAW: REPO / "tests" / "spark" / "data", GOLD: out}
    )
    assert result["copied"] == 3
    assert any(info.name.endswith(".parquet") for info in result["files"])
    assert any(out.joinpath("orders").glob("*.parquet"))


def test_sql_cells_read_temp_views_made_from_mapped_paths(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        f'spark.read.csv("{RAW}/orders.csv", header=True).createOrReplaceTempView("orders")',
        sql("SELECT COUNT(*) AS n FROM orders"),
        paths={RAW: REPO / "tests" / "spark" / "data"},
    )
    assert result["_sqldf"].collect()[0].n == 3


def test_patches_are_undone_after_a_run(tmp_path: Path) -> None:
    before = originals()
    run(tmp_path, "pass")
    run(tmp_path, 'dbutils.notebook.exit("early")')
    assert originals() == before


def test_patches_are_undone_after_a_crash(tmp_path: Path) -> None:
    before = originals()
    with pytest.raises(RuntimeError):
        run(tmp_path, "raise RuntimeError('crash')")
    assert originals() == before


# Misuse


def test_reading_an_unmapped_path_is_an_error_at_the_notebook_line(tmp_path: Path) -> None:
    with pytest.raises(PathMappingError, match="not mapped") as error:
        run(tmp_path, "x = 1", f'spark.read.csv("{OTHER}/a.csv")')
    assert ("notebook.py", 5) in lines_in_traceback(error)


def test_writing_inside_the_project_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(PathMappingError, match="project folder"):
        run(
            tmp_path,
            f'spark.range(1).write.parquet("{GOLD}/out")',
            paths={GOLD: tmp_path / "gold"},
        )
    assert not (tmp_path / "gold").exists()


def test_path_inside_sql_text_is_an_error_with_the_notebook_line(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedFeatureError, match="cannot redirect") as error:
        run(
            tmp_path,
            sql(f"SELECT * FROM csv.`{RAW}/orders.csv`"),
            paths={RAW: REPO / "tests" / "spark" / "data"},
        )
    assert any("notebook.py, line 3" in note for note in error.value.__notes__)


def test_paths_are_not_redirected_after_the_run(tmp_path: Path) -> None:
    result = run(tmp_path, "pass", paths={RAW: REPO / "tests" / "spark" / "data"})
    # Spark itself now tries to reach the cloud, which it has no driver for.
    with pytest.raises(Py4JJavaError, match="azurebfs"):
        result.session.read.csv(f"{RAW}/orders.csv")


# Widget values in SQL


def test_sql_marker_gets_the_widget_value_from_the_test(tmp_path: Path) -> None:
    result = run(tmp_path, sql("SELECT :run_date AS d"), widgets={"run_date": "2026-12-01"})
    assert result["_sqldf"].collect()[0].d == "2026-12-01"


def test_sql_marker_gets_a_widget_defined_by_the_notebook(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        'dbutils.widgets.text("store", "east")',
        'spark.createDataFrame([("east", 4), ("west", 2)], ["store", "qty"])'
        '.createOrReplaceTempView("orders")',
        sql("SELECT qty FROM orders WHERE store = :store"),
    )
    assert [row.qty for row in result["_sqldf"].collect()] == [4]


def test_colons_in_quotes_comments_and_names_are_not_markers(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        sql("SELECT ':missing' AS s, '12:30' AS t, 1 AS `a:b` -- :also_missing"),
    )
    assert result["_sqldf"].collect()[0].s == ":missing"


def test_older_syntax_in_a_comment_is_ignored(tmp_path: Path) -> None:
    result = run(tmp_path, sql("SELECT 1 AS n -- was ${run_date}"))
    assert result["_sqldf"].collect()[0].n == 1


def test_python_cells_pass_their_own_sql_parameters(tmp_path: Path) -> None:
    result = run(tmp_path, 'n = spark.sql("SELECT :n AS n", args={"n": 3}).collect()[0].n')
    assert result["n"] == 3


# Misuse


@pytest.mark.parametrize("text", ["'${run_date}'", "${run_date}", "'${ run_date }'"])
def test_older_widget_syntax_is_an_error_that_says_what_to_do(tmp_path: Path, text: str) -> None:
    with pytest.raises(UnsupportedFeatureError, match=r":run_date") as error:
        run(tmp_path, sql(f"SELECT {text} AS d"), widgets={"run_date": "2026-12-01"})
    assert any("notebook.py, line 3" in note for note in error.value.__notes__)


def test_sql_marker_without_a_widget_is_an_error_with_the_notebook_line(tmp_path: Path) -> None:
    with pytest.raises(WidgetError, match="'run_dat'") as error:
        run(tmp_path, sql("SELECT :run_dat AS d"), widgets={"run_date": "2026-12-01"})
    assert any("notebook.py, line 3" in note for note in error.value.__notes__)


# Widget values that the notebook never uses


def test_widget_value_the_notebook_never_uses_gives_a_warning(tmp_path: Path) -> None:
    with pytest.warns(LakePreflightWarning) as caught:
        run(
            tmp_path,
            'dbutils.widgets.text("run_date", "")\nrun_date = dbutils.widgets.get("run_date")',
            widgets={"run_dat": "2026-12-01"},
        )
    (warning,) = caught
    message = str(warning.message)
    assert "notebook.py" in message
    assert "'run_dat'" in message
    assert "Widgets the notebook used: 'run_date'" in message
    assert warning.filename == __file__  # the caller, not a line inside LakePreflight


def test_no_warning_when_every_widget_value_is_used(tmp_path: Path) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", LakePreflightWarning)
        run(
            tmp_path,
            'dbutils.widgets.text("store", "north")',
            "all_values = dbutils.widgets.getAll()",
            sql("SELECT :run_date AS d"),
            widgets={"store": "south", "run_date": "2026-12-01"},
        )


def test_sql_marker_uses_a_widget_value(tmp_path: Path) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", LakePreflightWarning)
        run(tmp_path, sql("SELECT :run_date AS d"), widgets={"run_date": "2026-12-01"})


def test_notebook_that_exits_before_reading_a_value_gives_a_warning(tmp_path: Path) -> None:
    with pytest.warns(LakePreflightWarning, match="'store'"):
        run(
            tmp_path,
            'dbutils.notebook.exit("nothing to do")',
            'dbutils.widgets.get("store")',
            widgets={"store": "south"},
        )


def test_a_crash_gives_its_error_and_no_widget_warning(tmp_path: Path) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", LakePreflightWarning)
        with pytest.raises(RuntimeError):
            run(tmp_path, "raise RuntimeError('crash')", widgets={"store": "south"})


# Misuse


def test_widget_warning_can_be_made_an_error(tmp_path: Path) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", LakePreflightWarning)
        with pytest.raises(LakePreflightWarning, match="'run_dat'"):
            run(tmp_path, "pass", widgets={"run_dat": "2026-12-01"})


def test_lakepreflight_warning_is_a_user_warning() -> None:
    assert issubclass(LakePreflightWarning, UserWarning)


# The run's session is the active one, for notebooks that ask Spark for it instead of
# using `spark`.

IMPORT_SESSION = "from pyspark.sql import SparkSession"


def sessions_outside_a_run() -> tuple[SparkSession | None, SparkSession]:
    return SparkSession.getActiveSession(), SparkSession.builder.getOrCreate()


def test_get_or_create_and_get_active_session_give_the_runs_session(tmp_path: Path) -> None:
    result = run(
        tmp_path,
        IMPORT_SESSION,
        "built = SparkSession.builder.getOrCreate()\nactive = SparkSession.getActiveSession()",
    )
    assert result["built"] is result.session
    assert result["active"] is result.session


def test_temp_view_made_through_get_or_create_stays_in_its_run(tmp_path: Path) -> None:
    make_view = 'SparkSession.builder.getOrCreate().range(1).createTempView("asked_for")'
    first = run(tmp_path, IMPORT_SESSION, make_view)
    second = run(tmp_path, IMPORT_SESSION, "views = SparkSession.getActiveSession().catalog")
    assert first.table("asked_for").count() == 1
    assert "asked_for" not in [table.name for table in second["views"].listTables()]


@pytest.mark.parametrize(
    "last_cell",
    ["pass", 'dbutils.notebook.exit("early")'],
    ids=["finished", "exited"],
)
def test_sessions_outside_the_run_are_put_back(tmp_path: Path, last_cell: str) -> None:
    before = sessions_outside_a_run()
    # createDataFrame makes its session active, and PySpark never undoes that itself.
    run(tmp_path, 'spark.createDataFrame([(1,)], ["n"])', last_cell)
    assert sessions_outside_a_run() == before


def test_sessions_outside_the_run_are_put_back_after_a_crash(tmp_path: Path) -> None:
    before = sessions_outside_a_run()
    with pytest.raises(RuntimeError):
        run(tmp_path, 'spark.createDataFrame([(1,)], ["n"])', "raise RuntimeError('crash')")
    assert sessions_outside_a_run() == before


def test_spark_itself_sees_the_runs_session_as_active(tmp_path: Path) -> None:
    # Spark's own code finds the active session on the Java side, not through Python.
    result = run(
        tmp_path,
        "java = spark._jvm.org.apache.spark.sql.SparkSession.getActiveSession().get()\n"
        "same = java.equals(spark._jsparkSession)",
    )
    assert result["same"] is True


# Misuse


def test_temp_view_of_a_run_is_not_in_the_session_outside_it(tmp_path: Path) -> None:
    run(tmp_path, IMPORT_SESSION, 'SparkSession.builder.getOrCreate().range(1).createTempView("v")')
    with pytest.raises(AnalysisException):
        SparkSession.builder.getOrCreate().table("v")
