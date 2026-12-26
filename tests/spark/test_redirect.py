from collections.abc import Callable
from pathlib import Path

import pytest
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.readwriter import DataFrameReader, DataFrameWriter
from pyspark.sql.streaming import DataStreamReader, DataStreamWriter

from lakepreflight.errors import PathMappingError, SessionError, UnsupportedFeatureError
from lakepreflight.paths import PathMap, redirect_paths
from lakepreflight.session import shared_session

pytestmark = pytest.mark.spark

RAW = "abfss://raw@acct.dfs.core.windows.net"  # mapped to committed test data
GOLD = "abfss://gold@acct.dfs.core.windows.net"  # mapped to a temporary folder
FORMATS = ["csv", "json", "parquet", "orc", "text"]
PATCHED = [
    *((DataFrameReader, name) for name in [*FORMATS, "load", "option", "options"]),
    *((DataFrameWriter, name) for name in [*FORMATS, "save", "option", "options"]),
    *((DataStreamReader, name) for name in [*FORMATS, "load", "table"]),
    *((DataStreamWriter, name) for name in ["start", "toTable"]),
    (SparkSession, "sql"),
]


@pytest.fixture
def spark() -> SparkSession:
    return shared_session()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    data = tmp_path / "project" / "tests" / "data"
    data.mkdir(parents=True)
    (data / "orders.csv").write_text("store,qty\nnorth,2\nsouth,3\n")
    return tmp_path / "project"


@pytest.fixture
def out(tmp_path: Path) -> Path:
    return tmp_path / "out"


@pytest.fixture
def paths(project: Path, out: Path) -> PathMap:
    return PathMap({RAW: project / "tests" / "data", GOLD: out}, project=project)


def stores(spark: SparkSession) -> DataFrame:
    return spark.createDataFrame([("north",), ("south",)], ["store"])


def originals() -> dict[tuple[type, str], object]:
    return {(cls, name): cls.__dict__.get(name) for cls, name in PATCHED}


# Reading and writing through mapped paths


def test_reads_committed_test_data_through_its_cloud_path(
    spark: SparkSession, paths: PathMap
) -> None:
    with redirect_paths(paths):
        orders = spark.read.csv(f"{RAW}/orders.csv", header=True)
        assert sorted(row.store for row in orders.collect()) == ["north", "south"]
        assert spark.read.format("csv").load(path=f"{RAW}/orders.csv").count() == 3


@pytest.mark.parametrize("fmt", FORMATS)
def test_each_format_writes_and_reads_through_mapped_paths(
    spark: SparkSession, paths: PathMap, out: Path, fmt: str
) -> None:
    with redirect_paths(paths):
        getattr(stores(spark).write, fmt)(f"{GOLD}/{fmt}")
        assert getattr(spark.read, fmt)(f"{GOLD}/{fmt}").count() == 2
    assert (out / fmt / "_SUCCESS").exists()


def test_save_and_load_use_mapped_paths(spark: SparkSession, paths: PathMap, out: Path) -> None:
    with redirect_paths(paths):
        stores(spark).write.format("parquet").mode("overwrite").save(f"{GOLD}/saved")
        assert spark.read.format("parquet").load(f"{GOLD}/saved").count() == 2
    assert (out / "saved" / "_SUCCESS").exists()


@pytest.mark.parametrize("key", ["path", "PATH"])
def test_path_given_as_an_option_is_mapped(
    spark: SparkSession, paths: PathMap, out: Path, key: str
) -> None:
    with redirect_paths(paths):
        stores(spark).write.format("json").option(key, f"{GOLD}/by-option").save()
        stores(spark).write.format("json").options(**{key: f"{GOLD}/by-options"}).save()
        assert spark.read.format("json").option(key, f"{GOLD}/by-option").load().count() == 2
        assert spark.read.format("json").options(**{key: f"{GOLD}/by-options"}).load().count() == 2
    assert (out / "by-option" / "_SUCCESS").exists()
    assert (out / "by-options" / "_SUCCESS").exists()


def test_every_path_is_mapped_when_several_are_given(spark: SparkSession, paths: PathMap) -> None:
    with redirect_paths(paths):
        stores(spark).write.parquet(f"{GOLD}/a")
        stores(spark).write.parquet(f"{GOLD}/b")
        assert spark.read.parquet(f"{GOLD}/a", f"{GOLD}/b").count() == 4
        assert spark.read.load([f"{GOLD}/a", f"{GOLD}/b"], format="parquet").count() == 4
        assert spark.read.text([f"{RAW}/orders.csv", f"{RAW}/orders.csv"]).count() == 6


def test_values_that_are_not_paths_are_left_alone(spark: SparkSession, paths: PathMap) -> None:
    lines = spark.sparkContext.parallelize(["store,qty", "east,4"])
    with redirect_paths(paths):
        assert spark.read.csv(lines, header=True).collect()[0].store == "east"
        assert (
            spark.read.format("csv").option("header", True).load(f"{RAW}/orders.csv").count() == 2
        )


def test_temp_views_still_work(spark: SparkSession, paths: PathMap) -> None:
    with redirect_paths(paths):
        stores(spark).createOrReplaceTempView("lakepreflight_stores")
        assert spark.table("lakepreflight_stores").count() == 2


# Contract: fs_volumes_dbfs_prefix, checked on Databricks on 2026-12-26. Spark reads and
# writes dbfs:/Volumes/... as the same files as /Volumes/..., whichever spelling is mapped.
@pytest.mark.parametrize("key", ["/Volumes/main/raw/files", "dbfs:/Volumes/main/raw/files"])
def test_volume_is_read_and_written_with_either_spelling(
    spark: SparkSession, project: Path, out: Path, key: str
) -> None:
    volume = key.removeprefix("dbfs:")
    mapping = {key: project / "tests" / "data", "/Volumes/main/gold/files": out}
    with redirect_paths(PathMap(mapping, project=project)):
        for path in (f"{volume}/orders.csv", f"dbfs:{volume}/orders.csv"):
            assert spark.read.csv(path, header=True).count() == 2
        stores(spark).write.parquet("dbfs:/Volumes/main/gold/files/stores")
        assert spark.read.parquet("/Volumes/main/gold/files/stores").count() == 2
    assert (out / "stores" / "_SUCCESS").exists()


# Paths the notebook may not use


@pytest.mark.parametrize("path", ["/Volumes/main/other/a.csv", "dbfs:/Volumes/main/other/a.csv"])
def test_reading_an_unmapped_volume_is_an_error_with_either_spelling(
    spark: SparkSession, project: Path, path: str
) -> None:
    paths = PathMap({"/Volumes/main/raw/files": project / "tests" / "data"}, project=project)
    with redirect_paths(paths), pytest.raises(PathMappingError, match="Volumes/main/other"):
        spark.read.csv(path)


@pytest.mark.parametrize(
    "read",
    [
        lambda spark: spark.read.csv("s3://elsewhere/orders.csv"),
        lambda spark: spark.read.json("s3://elsewhere/orders.json"),
        lambda spark: spark.read.orc("s3://elsewhere/orders"),
        lambda spark: spark.read.text("s3://elsewhere/orders.txt"),
        lambda spark: spark.read.load("s3://elsewhere/orders"),
        lambda spark: spark.read.parquet(f"{RAW}/orders.csv", "s3://elsewhere/orders"),
        lambda spark: spark.read.option("path", "s3://elsewhere/orders"),
        lambda spark: spark.read.options(path="s3://elsewhere/orders"),
    ],
    ids=["csv", "json", "orc", "text", "load", "parquet", "option", "options"],
)
def test_reading_an_unmapped_path_is_an_error(
    spark: SparkSession, paths: PathMap, read: Callable[[SparkSession], object]
) -> None:
    with redirect_paths(paths), pytest.raises(PathMappingError, match="s3://elsewhere"):
        read(spark)


@pytest.mark.parametrize(
    "write",
    [
        lambda df: df.write.csv(f"{RAW}/new"),
        lambda df: df.write.json(f"{RAW}/new"),
        lambda df: df.write.parquet(f"{RAW}/new"),
        lambda df: df.write.orc(f"{RAW}/new"),
        lambda df: df.write.text(f"{RAW}/new"),
        lambda df: df.write.save(f"{RAW}/new"),
        lambda df: df.write.option("path", f"{RAW}/new"),
        lambda df: df.write.options(path=f"{RAW}/new"),
    ],
    ids=["csv", "json", "parquet", "orc", "text", "save", "option", "options"],
)
def test_writing_inside_the_project_is_an_error(
    spark: SparkSession, paths: PathMap, project: Path, write: Callable[[DataFrame], object]
) -> None:
    with redirect_paths(paths), pytest.raises(PathMappingError, match="project folder"):
        write(stores(spark))
    assert not (project / "tests" / "data" / "new").exists()


def test_writing_to_an_unmapped_path_is_an_error(spark: SparkSession, paths: PathMap) -> None:
    with redirect_paths(paths), pytest.raises(PathMappingError, match="s3://elsewhere"):
        stores(spark).write.parquet("s3://elsewhere/stores")


@pytest.mark.parametrize(
    "stream",
    [
        lambda spark, rate: spark.readStream.format("cloudFiles").load(f"{RAW}/orders"),
        lambda spark, rate: spark.readStream.csv(f"{RAW}/orders"),
        lambda spark, rate: spark.readStream.table("orders"),
        lambda spark, rate: rate.writeStream.start(f"{GOLD}/stream"),
        lambda spark, rate: rate.writeStream.toTable("stream"),
    ],
    ids=["auto loader", "csv", "table", "start", "toTable"],
)
def test_streaming_is_an_error_that_says_what_to_do(
    spark: SparkSession, paths: PathMap, stream: Callable[[SparkSession, DataFrame], object]
) -> None:
    rate = spark.readStream.format("rate").load()  # built before the patch, for the writers
    with redirect_paths(paths), pytest.raises(UnsupportedFeatureError) as caught:
        stream(spark, rate)
    assert "Streaming is not supported" in str(caught.value)
    assert "spark.read" in str(caught.value)


def test_paths_inside_sql_text_are_an_error(spark: SparkSession, paths: PathMap) -> None:
    query = f"SELECT * FROM csv.`{RAW}/orders.csv`"
    with redirect_paths(paths):
        with pytest.raises(UnsupportedFeatureError, match="cannot redirect"):
            spark.sql(query)
        with pytest.raises(UnsupportedFeatureError, match="cannot redirect"):
            spark.newSession().sql(sqlQuery=query)  # each run gets its own session


def test_ordinary_sql_still_works(spark: SparkSession, paths: PathMap) -> None:
    with redirect_paths(paths):
        spark.read.csv(f"{RAW}/orders.csv", header=True).createOrReplaceTempView("lp_orders")
        total = spark.sql("SELECT SUM(qty) AS total FROM lp_orders").collect()[0].total
        assert total == 5
        assert spark.sql("SELECT {n} AS n", n=7).collect()[0].n == 7  # arguments still pass through


# Putting everything back


def test_the_original_methods_are_back_after_the_run(paths: PathMap) -> None:
    before = originals()
    with redirect_paths(paths):
        assert originals() != before
    assert originals() == before


def test_the_original_methods_are_back_after_a_crash(spark: SparkSession, paths: PathMap) -> None:
    before = originals()
    with pytest.raises(ZeroDivisionError), redirect_paths(paths):
        stores(spark).write.parquet(f"{GOLD}/before-crash")
        1 / 0  # noqa: B018
    assert originals() == before
    with pytest.raises(Exception) as caught:  # Spark's own error, not ours, once restored
        spark.read.parquet("s3://elsewhere/orders")
    assert not isinstance(caught.value, PathMappingError)


def test_redirecting_twice_at_once_is_an_error(paths: PathMap) -> None:
    before = originals()
    with redirect_paths(paths):
        inside = originals()
        with pytest.raises(SessionError, match="one notebook at a time"), redirect_paths(paths):
            pass
        assert originals() == inside  # the first patch is still in place
    assert originals() == before
