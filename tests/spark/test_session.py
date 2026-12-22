import os
import sys
from pathlib import Path

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from lakepreflight.errors import LakePreflightError, SessionError
from lakepreflight.session import shared_session

pytestmark = pytest.mark.spark


def local_path(conf_value: str) -> Path:
    """Spark may give a folder as a file: address."""
    return Path(conf_value.removeprefix("file:")).resolve()


def test_every_call_gives_the_same_session() -> None:
    assert shared_session() is shared_session()


def test_settings_are_fast_and_the_same_on_every_machine() -> None:
    conf = shared_session().conf
    assert conf.get("spark.master") == "local[1]"
    assert conf.get("spark.ui.enabled") == "false"
    assert conf.get("spark.sql.shuffle.partitions") == "1"
    assert conf.get("spark.sql.session.timeZone") == "UTC"
    # Bound to this machine only, so no network is needed.
    assert conf.get("spark.driver.host") == "127.0.0.1"
    assert conf.get("spark.driver.bindAddress") == "127.0.0.1"


def test_tables_are_written_outside_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    spark = shared_session(project=project)
    spark.sql("CREATE TABLE lakepreflight_check USING parquet AS SELECT 1 AS n")
    try:
        warehouse = local_path(spark.conf.get("spark.sql.warehouse.dir") or "")
        assert (warehouse / "lakepreflight_check").is_dir()
        assert not warehouse.is_relative_to(project.resolve())
        assert list(project.iterdir()) == []  # no spark-warehouse, metastore_db or derby.log
    finally:
        spark.sql("DROP TABLE lakepreflight_check")


def test_a_stopped_session_is_started_again(monkeypatch: pytest.MonkeyPatch) -> None:
    shared_session().stop()
    # Workers must not use this, and the test's own setting must be left as it was.
    monkeypatch.setenv("PYSPARK_PYTHON", "python-that-does-not-exist")
    spark = shared_session()
    assert os.environ["PYSPARK_PYTHON"] == "python-that-does-not-exist"
    shout = F.udf(lambda text: text.upper())
    rows = spark.createDataFrame([("north",)], ["store"]).select(shout("store")).collect()
    assert rows[0][0] == "NORTH"


def test_existing_session_that_writes_inside_the_project_is_an_error(tmp_path: Path) -> None:
    project = tmp_path / "project"
    shared_session().stop()
    other = (
        SparkSession.builder.master("local[1]")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.warehouse.dir", str(project / "spark-warehouse"))
        .getOrCreate()
    )
    try:
        with pytest.raises(SessionError) as caught:
            shared_session(project=project)
        message = str(caught.value)
        assert "already running" in message
        assert "inside the project folder" in message
    finally:
        other.stop()
    assert shared_session().conf.get("spark.master") == "local[1]"  # usable again afterwards


def test_session_error_can_be_caught_as_a_lakepreflight_error() -> None:
    assert issubclass(SessionError, LakePreflightError)


def test_workers_use_the_python_that_runs_the_tests() -> None:
    spark = shared_session()
    version = F.udf(lambda _: ".".join(map(str, __import__("sys").version_info[:2])))
    (row,) = spark.range(1).select(version("id")).collect()
    assert row[0] == ".".join(map(str, sys.version_info[:2]))
