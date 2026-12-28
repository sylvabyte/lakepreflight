import os
import subprocess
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


# Starting Spark with no network. Spark's start-up asks Java for this machine's address,
# and Java finds it by looking up the machine's name, unless SPARK_LOCAL_IP is set. With
# no network, the lookup fails whenever the name is not in the hosts file. An empty hosts
# file for Java gives the same situation on any machine. Each test starts Spark in a new
# process, so the shared session of this test run is not touched.

START = """
import os
from lakepreflight.session import shared_session
spark = shared_session()
print("count", spark.range(3).count())
print("spark saw", spark.sparkContext._jvm.java.lang.System.getenv("SPARK_LOCAL_IP"))
print("left behind", os.environ.get("SPARK_LOCAL_IP"))
"""


def start_spark(tmp_path: Path, **env: str) -> "subprocess.CompletedProcess[str]":
    clean = {
        k: v for k, v in os.environ.items() if k not in ("SPARK_LOCAL_IP", "JAVA_TOOL_OPTIONS")
    }
    return subprocess.run(
        [sys.executable, "-c", START],
        cwd=tmp_path,
        env={**clean, **env},
        capture_output=True,
        text=True,
        timeout=180,
    )


def no_name_lookup(tmp_path: Path) -> str:
    hosts = tmp_path / "empty_hosts"
    hosts.write_text("")
    return f"-Djdk.net.hosts.file={hosts}"


def test_spark_starts_when_the_machine_name_cannot_be_looked_up(tmp_path: Path) -> None:
    run = start_spark(tmp_path, JAVA_TOOL_OPTIONS=no_name_lookup(tmp_path))
    assert run.returncode == 0, run.stderr[-3000:]
    assert "count 3" in run.stdout


def test_the_address_is_set_only_while_spark_starts(tmp_path: Path) -> None:
    run = start_spark(tmp_path)
    assert run.returncode == 0, run.stderr[-3000:]
    assert "spark saw 127.0.0.1" in run.stdout
    assert "left behind None" in run.stdout


def test_an_address_of_your_own_is_given_to_spark_unchanged(tmp_path: Path) -> None:
    run = start_spark(tmp_path, SPARK_LOCAL_IP="localhost")
    assert run.returncode == 0, run.stderr[-3000:]
    assert "spark saw localhost" in run.stdout
    assert "left behind localhost" in run.stdout


# Misuse


def test_a_wrong_address_of_your_own_is_not_replaced(tmp_path: Path) -> None:
    run = start_spark(tmp_path, SPARK_LOCAL_IP="no-such-host.invalid")
    assert run.returncode != 0
    assert "no-such-host.invalid" in run.stderr
