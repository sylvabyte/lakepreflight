"""Run a Databricks notebook on this machine, with local Spark and a stand-in `dbutils`."""

import os
import re
import warnings
from collections.abc import Iterator, Mapping
from contextlib import chdir, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lakepreflight.dbutils import DBUtils
from lakepreflight.dbutils.widgets import Widgets
from lakepreflight.errors import LakePreflightWarning, NotebookExit, UnsupportedFeatureError
from lakepreflight.notebook import SQL_COMMENT_OR_QUOTE, Cell, read_cells
from lakepreflight.paths import PathMap, redirect_paths
from lakepreflight.session import shared_session

if TYPE_CHECKING:
    from pyspark.sql import DataFrame, SparkSession


@dataclass
class RunResult:
    """What a notebook run left behind."""

    variables: dict[str, Any]
    session: "SparkSession" = field(repr=False)  # the run's own, which holds its temp views
    exit_value: str | None = None  # the value given to dbutils.notebook.exit
    displays: list[Any] = field(default_factory=list)  # what display() was given
    html: list[str] = field(default_factory=list)  # what displayHTML() was given

    def __getitem__(self, name: str) -> Any:
        if name not in self.variables:
            known = ", ".join(repr(key) for key in self.variables if not key.startswith("_"))
            raise KeyError(f"The notebook left no variable {name!r}. Variables: {known}.")
        return self.variables[name]

    def table(self, name: str) -> "DataFrame":
        """Read a temp view or table that the notebook created."""
        return self.session.table(name)


# `:run_date` gets a widget's value. Not `::`, which is a cast, nor `a:b` inside a name.
SQL_MARKER = re.compile(r"(?<![:\w]):([A-Za-z_]\w*)")
# `${run_date}` is the older way, which Spark itself would leave as plain text.
OLD_WIDGET_SYNTAX = re.compile(r"\$\{\s*([^}]*?)\s*\}")


def without_comments(sql: str, hide_quoted: bool) -> str:
    """The same SQL with comments blanked and, if asked, quoted text and names hidden."""

    def hide(match: re.Match[str]) -> str:
        if match["comment"]:
            return " " * len(match[0])
        return "x" * len(match[0]) if hide_quoted else match[0]

    return SQL_COMMENT_OR_QUOTE.sub(hide, sql)


def widget_values(sql: str, widgets: Widgets) -> dict[str, str]:
    """The widget values that the statement asks for, as Databricks fills them in."""
    old = OLD_WIDGET_SYNTAX.search(without_comments(sql, hide_quoted=False))
    if old:
        name = old[1] or "name"
        raise UnsupportedFeatureError(
            f"{old[0]} is the older way to use a widget in SQL, and LakePreflight does not "
            f"support it. Write :{name} instead, without quotes around it."
        )
    names = SQL_MARKER.findall(without_comments(sql, hide_quoted=True))
    return {name: widgets.get(name) for name in names}


INSERT = re.compile(r"\s*INSERT\b", re.IGNORECASE)


class InsertResult:
    """Stands in for `_sqldf` after a `%sql` cell that ends with INSERT.

    Databricks then holds the counts `num_affected_rows` and `num_inserted_rows` in `_sqldf`,
    which local Spark does not give, so any use of it raises an error that says so.
    """

    def __init__(self, where: str) -> None:
        self._where = where

    def _refuse(self) -> UnsupportedFeatureError:
        return UnsupportedFeatureError(
            f"{self._where}: after this INSERT, Databricks holds the counts num_affected_rows "
            "and num_inserted_rows in _sqldf, which LakePreflight cannot give. Count the rows "
            "with a query instead, such as SELECT COUNT(*) FROM the table."
        )

    def __getattr__(self, name: str) -> Any:
        raise self._refuse()

    def __getitem__(self, key: object) -> Any:
        raise self._refuse()

    def __repr__(self) -> str:
        return f"<_sqldf after the INSERT at {self._where}, which LakePreflight cannot give>"


def insert_result(notebook: Path, cell: Cell) -> InsertResult | None:
    """The stand-in for `_sqldf` if the statement is an INSERT, else None."""
    code = without_comments(cell.source, hide_quoted=True)
    if not INSERT.match(code):
        return None
    start = len(code) - len(code.lstrip())
    line = cell.first_line + code.count("\n", 0, start)  # INSERT itself, after any comments
    return InsertResult(f"{notebook}, line {line}")


def run_sql(spark: "SparkSession", notebook: Path, cell: Cell, widgets: Widgets) -> "DataFrame":
    try:
        args = widget_values(cell.source, widgets)
        # Spark fills in the values itself, so quoting is always right.
        return spark.sql(cell.source, args=args) if args else spark.sql(cell.source)
    except Exception as error:
        # Spark's own error is kept, so tests can still catch it by its type.
        error.add_note(f"{notebook}, line {cell.first_line}: in this %sql statement.")
        raise


@contextmanager
def made_active(session: "SparkSession") -> Iterator[None]:
    """Make `session` the one that `SparkSession.builder.getOrCreate()` and
    `SparkSession.getActiveSession()` return, then put back the ones from before,
    even after an error.

    PySpark keeps these in class attributes, and Spark's Java side keeps its own.
    Both are the same in PySpark 3.5, 4.0 and 4.1.
    """
    from pyspark.sql import SparkSession

    jvm = session._jvm
    assert jvm is not None  # only None after the session is stopped
    # PySpark 4 names the Java class; PySpark 3.5 has only the one.
    java_class = getattr(SparkSession, "_get_j_spark_session_class", None)
    java = java_class(jvm) if java_class else jvm.SparkSession

    def use(default: "SparkSession | None", active: "SparkSession | None") -> None:
        SparkSession._instantiatedSession = default
        SparkSession._activeSession = active
        if default is None:
            java.clearDefaultSession()
        else:
            java.setDefaultSession(default._jsparkSession)
        if active is None:
            java.clearActiveSession()
        else:
            java.setActiveSession(active._jsparkSession)

    saved = (SparkSession._instantiatedSession, SparkSession._activeSession)
    use(session, session)
    try:
        yield
    finally:
        use(*saved)


def run_notebook(
    path: str | os.PathLike[str],
    *,
    widgets: Mapping[str, str] | None = None,
    secrets: Mapping[str, Mapping[str, str]] | None = None,
    paths: Mapping[str, str | os.PathLike[str]] | None = None,
    project: str | os.PathLike[str] | None = None,
) -> RunResult:
    """Run every cell of the notebook in order and return what it left behind.

    The notebook runs as ordinary code on this machine, with the same access as the test.
    `project` is the user's repository, the current folder unless given.
    """
    # Resolved now, because the run changes folder, where a relative path would point elsewhere.
    notebook = Path(path).resolve()
    project = Path.cwd() if project is None else Path(project)
    cells = read_cells(notebook)  # before Spark starts, so format errors come quickly
    # Spark and dbutils.fs get the same paths and project, so they follow the same rules.
    path_map = PathMap(paths or {}, project=project)
    dbutils = DBUtils(widgets=widgets, secrets=secrets, paths=paths, project=project)
    # A session of its own, so that temp views from other runs are not visible.
    spark: SparkSession = shared_session(project=project).newSession()

    result = RunResult(variables={}, session=spark)
    provided = {
        "__name__": "__main__",
        "spark": spark,
        "dbutils": dbutils,
        "display": result.displays.append,
        "displayHTML": result.html.append,
    }
    result.variables.update(provided)
    # Spark's paths are redirected only during the run, and always put back afterwards.
    # So is the active session, for notebooks that ask Spark for it instead of using `spark`.
    # The run happens in the notebook's folder, where Databricks reads open("config.json").
    # The current folder belongs to the whole process, so it is put back even after an error.
    with redirect_paths(path_map), made_active(spark), chdir(notebook.parent):
        try:
            for cell in cells:
                if cell.language == "sql":
                    frame = run_sql(spark, notebook, cell, dbutils.widgets)
                    # As on Databricks: only a cell's last statement, if it returns columns.
                    if cell.ends_cell and frame.columns:
                        result.variables["_sqldf"] = frame
                    elif cell.ends_cell and (stand_in := insert_result(notebook, cell)):
                        result.variables["_sqldf"] = stand_in
                else:
                    # Blank lines in front, so tracebacks show the line in the notebook file.
                    source = "\n" * (cell.first_line - 1) + cell.source
                    exec(compile(source, str(notebook), "exec"), result.variables)
                    if dbutils.library._restart_requested:
                        # Databricks forgets every variable when Python restarts after the cell.
                        dbutils.library._restart_requested = False
                        result.variables.clear()
                        result.variables.update(provided)
        except NotebookExit as stop:
            result.exit_value = stop.value
    result.variables.pop("__builtins__", None)
    warn_about_unused_widgets(notebook, dbutils.widgets)
    return result


def warn_about_unused_widgets(notebook: Path, widgets: Widgets) -> None:
    """A value the notebook never used is often a typo, which would quietly leave the
    notebook on its default."""
    unused = widgets._never_used()
    if unused:
        used = ", ".join(map(repr, sorted(widgets._used))) or "none"
        warnings.warn(
            f"{notebook}: the test gave values for widgets that the notebook never defined "
            f"or read: {', '.join(map(repr, unused))}. Check the names. "
            f"Widgets the notebook used: {used}.",
            LakePreflightWarning,
            stacklevel=3,  # the code that called run_notebook
        )
