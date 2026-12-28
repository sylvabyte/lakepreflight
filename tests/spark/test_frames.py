"""assert_df_equal on real DataFrames."""

from decimal import Decimal

import pytest
from pyspark.sql import DataFrame, Row, SparkSession

from lakepreflight.frames import assert_df_equal
from lakepreflight.session import shared_session

pytestmark = pytest.mark.spark


@pytest.fixture
def spark() -> SparkSession:
    return shared_session()


@pytest.fixture
def sales(spark: SparkSession) -> DataFrame:
    return spark.createDataFrame(
        [("SOUTH", 6.0, "2026-12-01"), ("NORTH", 14.5, "2026-12-01")],
        "store string, total double, run_date string",
    )


def test_the_section_6_comparison_passes(sales: DataFrame) -> None:
    assert_df_equal(
        sales,
        [{"store": "NORTH", "total": 14.5}, {"store": "SOUTH", "total": 6.0}],
        columns=["store", "total"],
    )


def test_a_wrong_total_fails_with_a_short_difference(sales: DataFrame) -> None:
    with pytest.raises(AssertionError) as caught:
        assert_df_equal(
            sales,
            [{"store": "NORTH", "total": 14.0}, {"store": "SOUTH", "total": 6.0}],
            columns=["store", "total"],
        )
    assert "row where store='NORTH': total is 14.5, expected 14.0" in str(caught.value)


def test_without_columns_every_column_must_be_expected(sales: DataFrame) -> None:
    with pytest.raises(AssertionError) as caught:
        assert_df_equal(sales, [{"store": "NORTH", "total": 14.5}])
    message = str(caught.value)
    assert "only in actual: 'run_date'" in message
    assert "columns=" in message


def test_a_column_missing_from_actual_fails(sales: DataFrame) -> None:
    with pytest.raises(AssertionError) as caught:
        assert_df_equal(sales, [{"store": "NORTH", "qty": 2}], columns=["store", "qty"])
    message = str(caught.value)
    assert "actual has no column 'qty'" in message
    assert "'store', 'total', 'run_date'" in message


def test_an_expected_dataframe_is_compared_with_its_types(spark: SparkSession) -> None:
    actual = spark.createDataFrame([("A", 1)], "store string, qty bigint")
    assert_df_equal(actual, spark.createDataFrame([("A", 1)], "store string, qty bigint"))
    with pytest.raises(
        AssertionError, match="column 'qty' is bigint in actual, double in expected"
    ):
        assert_df_equal(actual, spark.createDataFrame([("A", 1.0)], "store string, qty double"))


def test_python_types_are_checked_against_spark_values(spark: SparkSession) -> None:
    actual = spark.createDataFrame([("A", 2)], "store string, qty bigint")
    with pytest.raises(AssertionError, match=r"qty is 2 \(int\), expected 2.0 \(float\)"):
        assert_df_equal(actual, [{"store": "A", "qty": 2.0}])


def test_rows_nulls_decimals_and_nested_values(spark: SparkSession) -> None:
    actual = spark.createDataFrame(
        [("A", None, Decimal("1.50"), [1, 2], {"k": "v"}, Row(sku="x", qty=1))],
        "store string, note string, price decimal(4,2), ids array<int>, "
        "tags map<string,string>, item struct<sku:string,qty:int>",
    )
    expected = Row(
        store="A",
        note=None,
        price=Decimal("1.50"),
        ids=[1, 2],
        tags={"k": "v"},
        item={"sku": "x", "qty": 1},
    )
    assert_df_equal(actual, [expected])


def test_tolerance_and_order(spark: SparkSession) -> None:
    actual = spark.createDataFrame([("A", 0.1 + 0.2), ("B", 1.0)], "store string, total double")
    with pytest.raises(AssertionError):
        assert_df_equal(actual, [{"store": "B", "total": 1.0}, {"store": "A", "total": 0.3}])
    assert_df_equal(
        actual, [{"store": "B", "total": 1.0}, {"store": "A", "total": 0.3}], tolerance=1e-9
    )
    with pytest.raises(AssertionError, match="row order counts"):
        assert_df_equal(
            actual,
            [{"store": "B", "total": 1.0}, {"store": "A", "total": 0.3}],
            ignore_order=False,
            tolerance=1e-9,
        )


def test_columns_with_dots_in_their_names(spark: SparkSession) -> None:
    actual = spark.createDataFrame([("A", 1)], "`store.name` string, qty int")
    assert_df_equal(actual, [{"store.name": "A"}], columns=["store.name"])


# Misuse


def test_actual_must_be_a_dataframe() -> None:
    with pytest.raises(TypeError, match="actual must be a DataFrame"):
        assert_df_equal([{"store": "A"}], [{"store": "A"}])


@pytest.mark.parametrize("expected", ["store", {"store": "A"}, [("A", 1)]])
def test_expected_must_be_a_dataframe_or_a_list_of_dictionaries(
    sales: DataFrame, expected: object
) -> None:
    with pytest.raises(TypeError, match="expected must be"):
        assert_df_equal(sales, expected)


def test_expected_rows_must_all_have_the_same_columns(sales: DataFrame) -> None:
    with pytest.raises(ValueError, match="expected row 2 has the columns 'store'"):
        assert_df_equal(
            sales, [{"store": "A", "total": 1.0}, {"store": "B"}], columns=["store", "total"]
        )
