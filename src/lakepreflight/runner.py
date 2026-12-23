"""Run a Databricks notebook on this machine, with local Spark and a stand-in `dbutils`."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lakepreflight.dbutils import DBUtils
from lakepreflight.errors import NotebookExit
from lakepreflight.notebook import Cell, read_cells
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


def run_sql(spark: "SparkSession", notebook: Path, cell: Cell) -> "DataFrame":
    try:
        return spark.sql(cell.source)
    except Exception as error:
        # Spark's own error is kept, so tests can still catch it by its type.
        error.add_note(f"{notebook}, line {cell.first_line}: in this %sql statement.")
        raise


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
    notebook = Path(path)
    project = Path.cwd() if project is None else Path(project)
    cells = read_cells(notebook)  # before Spark starts, so format errors come quickly
    # Spark and dbutils.fs get the same paths and project, so they follow the same rules.
    path_map = PathMap(paths or {}, project=project)
    dbutils = DBUtils(widgets=widgets, secrets=secrets, paths=paths, project=project)
    # A session of its own, so that temp views from other runs are not visible.
    spark: SparkSession = shared_session(project=project).newSession()

    result = RunResult(variables={}, session=spark)
    result.variables.update(
        __name__="__main__",
        spark=spark,
        dbutils=dbutils,
        display=result.displays.append,
        displayHTML=result.html.append,
    )
    # Spark's paths are redirected only during the run, and always put back afterwards.
    with redirect_paths(path_map):
        try:
            for cell in cells:
                if cell.language == "sql":
                    result.variables["_sqldf"] = run_sql(spark, notebook, cell)
                else:
                    # Blank lines in front, so tracebacks show the line in the notebook file.
                    source = "\n" * (cell.first_line - 1) + cell.source
                    exec(compile(source, str(notebook), "exec"), result.variables)
        except NotebookExit as stop:
            result.exit_value = stop.value
    result.variables.pop("__builtins__", None)
    return result
