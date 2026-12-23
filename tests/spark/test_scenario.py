"""A whole notebook run from start to finish, the way a user's test would run it."""

import json
import traceback
from pathlib import Path

import pytest
from pyspark.errors import AnalysisException
from pyspark.sql import SparkSession
from pyspark.sql.readwriter import DataFrameReader, DataFrameWriter
from pyspark.sql.streaming import DataStreamReader

from lakepreflight.errors import SecretError
from lakepreflight.runner import RunResult, run_notebook

pytestmark = pytest.mark.spark

# The real repository is the project, so on Maintainer A's WSL2 laptop it is under /mnt/c/.
REPO = Path(__file__).resolve().parents[2]
NOTEBOOK = REPO / "tests" / "spark" / "notebooks" / "weekly_revenue.py"
LANDING = "abfss://landing@shopdata.dfs.core.windows.net"
REPORTS = "abfss://reports@shopdata.dfs.core.windows.net"
PATCHED = [
    *((DataFrameReader, name) for name in ["csv", "load", "option", "options"]),
    *((DataFrameWriter, name) for name in ["parquet", "save", "option", "options"]),
    (DataStreamReader, "load"),
    (SparkSession, "sql"),
]


def originals() -> list[object]:
    return [cls.__dict__.get(name) for cls, name in PATCHED]


def run_weekly_revenue(tmp_path: Path, **changes: object) -> RunResult:
    arguments: dict[str, object] = {
        "widgets": {"week": "2026-W49", "currency": "USD"},
        "secrets": {"shop": {"token": "invented-token"}},
        "paths": {LANDING: REPO / "tests" / "spark" / "data", REPORTS: tmp_path / "reports"},
        "project": REPO,
    }
    return run_notebook(NOTEBOOK, **{**arguments, **changes})  # type: ignore[arg-type]


def test_whole_notebook_runs_and_gives_its_results(tmp_path: Path) -> None:
    before = originals()
    result = run_weekly_revenue(tmp_path)

    assert json.loads(result.exit_value or "") == {"stores": 2, "currency": "USD"}
    assert result["week"] == "2026-W49"  # from the test, not the notebook's default
    rows = sorted(result.table("revenue").collect())
    assert [(row.store, row.revenue) for row in rows] == [("east", 13.0), ("west", 12.0)]
    report = sorted(result["report"].collect())
    assert [(row.label, row.week) for row in report] == [
        ("East store", "2026-W49"),
        ("West store", "2026-W49"),
    ]
    assert result.displays == [result["report"]]
    assert any((tmp_path / "reports" / "weekly").glob("*.parquet"))
    assert originals() == before


def test_notebook_defaults_are_used_when_the_test_gives_no_value(tmp_path: Path) -> None:
    result = run_weekly_revenue(tmp_path, widgets={})
    assert result["week"] == "2026-W01"
    assert json.loads(result.exit_value or "")["currency"] == "EUR"


# A crash


def test_failing_python_cell_reports_its_line_and_undoes_the_patches(tmp_path: Path) -> None:
    before = originals()
    with pytest.raises(SecretError, match="'shop'") as error:
        run_weekly_revenue(tmp_path, secrets={})
    lines = [(Path(e.filename).name, e.lineno) for e in traceback.extract_tb(error.tb)]
    assert ("weekly_revenue.py", 11) in lines
    assert originals() == before
    assert not (tmp_path / "reports").exists()


def test_failing_sql_cell_reports_its_line_and_undoes_the_patches(tmp_path: Path) -> None:
    # Orders without a price column, so the first statement of the %sql cell fails.
    landing = tmp_path / "landing"
    landing.mkdir()
    (landing / "orders.csv").write_text("store,qty\neast,1\n")
    before = originals()
    with pytest.raises(AnalysisException) as error:
        run_weekly_revenue(tmp_path, paths={LANDING: landing, REPORTS: tmp_path / "reports"})
    assert any("weekly_revenue.py, line 25" in note for note in error.value.__notes__)
    assert originals() == before
    assert not (tmp_path / "reports").exists()
