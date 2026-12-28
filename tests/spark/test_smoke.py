"""Check that this machine can run Spark at all, before testing anything built on it."""

import pyspark
import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from lakepreflight.session import shared_session

pytestmark = pytest.mark.spark


@pytest.fixture
def spark() -> SparkSession:
    # The session that LakePreflight gives notebooks, so its settings are checked too.
    return shared_session()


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
