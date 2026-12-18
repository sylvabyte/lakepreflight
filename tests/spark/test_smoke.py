"""Check that this machine can run Spark at all, before testing anything built on it."""

import sys
from collections.abc import Iterator

import pyspark
import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

pytestmark = pytest.mark.spark


@pytest.fixture(scope="module")
def spark() -> Iterator[SparkSession]:
    with pytest.MonkeyPatch.context() as patch:
        # Otherwise Spark starts its workers with whichever `python3` is first on the PATH.
        patch.setenv("PYSPARK_PYTHON", sys.executable)
        session = (
            SparkSession.builder.master("local[1]")
            .appName("lakepreflight-smoke")
            .config("spark.ui.enabled", "false")
            .config("spark.sql.shuffle.partitions", "1")
            .getOrCreate()
        )
        yield session
        session.stop()


def test_python_and_java_sides_are_the_same_version(spark: SparkSession) -> None:
    assert spark.version == pyspark.__version__


def test_sql_query(spark: SparkSession) -> None:
    rows = spark.sql(
        "SELECT store, SUM(qty) AS total FROM VALUES ('north', 2), ('north', 1), ('south', 3) "
        "AS orders(store, qty) GROUP BY store ORDER BY store"
    ).collect()
    assert [(row.store, row.total) for row in rows] == [("north", 3), ("south", 3)]


def test_python_udf(spark: SparkSession) -> None:
    # A UDF needs a Python worker process, which a plain SQL query does not start.
    shout = F.udf(lambda text: text.upper())
    stores = spark.createDataFrame([("north",)], ["store"])
    rows = stores.select(shout("store").alias("loud")).collect()
    assert rows[0].loud == "NORTH"
