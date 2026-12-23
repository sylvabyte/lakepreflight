"""make_df builds small DataFrames for tests."""

from decimal import Decimal
from pathlib import Path

import pytest
from pyspark.sql import Row
from pyspark.sql.types import LongType, StringType, StructField, StructType

from lakepreflight.frames import assert_df_equal, make_df
from lakepreflight.runner import run_notebook
from lakepreflight.session import shared_session

pytestmark = pytest.mark.spark


def test_dictionaries_become_a_dataframe_with_inferred_types() -> None:
    df = make_df(
        [{"store": "NORTH", "qty": 3, "total": 14.5}, {"store": "SOUTH", "qty": 1, "total": 6.0}]
    )
    assert df.dtypes == [("store", "string"), ("qty", "bigint"), ("total", "double")]
    assert_df_equal(
        df,
        [{"store": "SOUTH", "qty": 1, "total": 6.0}, {"store": "NORTH", "qty": 3, "total": 14.5}],
    )


def test_columns_follow_the_first_row_and_later_rows_may_order_keys_freely() -> None:
    df = make_df([{"b": "x", "a": 1}, {"a": 2, "b": "y"}])
    assert df.columns == ["b", "a"]
    assert_df_equal(df, [{"b": "x", "a": 1}, {"b": "y", "a": 2}])


def test_a_ddl_schema_sets_the_types() -> None:
    df = make_df(
        [{"store": "NORTH", "total": Decimal("14.50")}], "store string, total decimal(10,2)"
    )
    assert df.dtypes == [("store", "string"), ("total", "decimal(10,2)")]
    assert_df_equal(df, [{"store": "NORTH", "total": Decimal("14.50")}])


def test_a_struct_type_schema_and_rows_work() -> None:
    schema = StructType([StructField("store", StringType()), StructField("qty", LongType())])
    df = make_df([Row(store="NORTH", qty=3), {"store": "SOUTH", "qty": None}], schema)
    assert df.schema == schema
    assert_df_equal(df, [{"store": "NORTH", "qty": 3}, {"store": "SOUTH", "qty": None}])


def test_no_rows_with_a_schema_gives_an_empty_dataframe() -> None:
    df = make_df([], "store string, total double")
    assert df.dtypes == [("store", "string"), ("total", "double")]
    assert df.count() == 0


def test_outside_a_run_it_uses_the_shared_session() -> None:
    assert make_df([{"a": 1}]).sparkSession is shared_session()


def test_inside_a_run_it_uses_the_runs_session(tmp_path: Path) -> None:
    path = tmp_path / "uses_make_df.py"
    path.write_text(
        "# Databricks notebook source\n"
        "from lakepreflight import make_df\n"
        "df = make_df([{'a': 1}])\n"
        "df.createOrReplaceTempView('made')\n"
    )
    result = run_notebook(path, project=tmp_path)
    assert result["df"].sparkSession is result.session
    assert_df_equal(result.table("made"), [{"a": 1}])


# Misuse


@pytest.mark.parametrize(
    "rows",
    ["store", {"store": "NORTH"}, [("NORTH", 1)], [{"a": 1}, "b"], (row for row in [{"a": 1}])],
)
def test_rows_must_be_a_list_of_dictionaries(rows: object) -> None:
    with pytest.raises(TypeError, match="rows must be a list of dictionaries"):
        make_df(rows)  # type: ignore[arg-type]


def test_the_schema_must_be_ddl_text_or_a_struct_type() -> None:
    with pytest.raises(TypeError, match="schema must be"):
        make_df([{"a": 1}], ["a"])  # type: ignore[arg-type]


def test_no_rows_and_no_schema_is_refused() -> None:
    with pytest.raises(ValueError, match="no rows.*schema"):
        make_df([])


def test_rows_must_all_have_the_same_columns() -> None:
    with pytest.raises(ValueError, match="row 2 has the columns 'a', but row 1 has 'a', 'b'"):
        make_df([{"a": 1, "b": 2}, {"a": 3}])


@pytest.mark.parametrize(
    ("rows", "names"),
    [
        ([{"store": "NORTH"}], "'store'"),  # a column is missing
        ([{"store": "NORTH", "total": 1.0, "qty": 2}], "'store', 'total', 'qty'"),  # one extra
    ],
)
def test_rows_must_have_the_schemas_columns(rows: list[dict[str, object]], names: str) -> None:
    with pytest.raises(
        ValueError, match=f"row 1 has the columns {names}, but the schema has 'store', 'total'"
    ):
        make_df(rows, "store string, total double")


def test_a_column_of_only_nulls_needs_a_schema() -> None:
    with pytest.raises(ValueError, match="column 'qty' holds only nulls.*schema"):
        make_df([{"store": "NORTH", "qty": None}])
