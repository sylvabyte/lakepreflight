"""Tests for notebooks/daily_store_sales.py, which turns silver orders into revenue per store."""

import json

import pytest

from lakepreflight import assert_df_equal, make_df
from lakepreflight.errors import PathMappingError

RUN_DATE = "2026-12-01"
SILVER_SCHEMA = (
    "order_id string, store_id string, product string, quantity int, unit_price double, "
    "order_date string"
)


def volumes(notebook):
    return {
        "/Volumes/retail/raw": "tests/data",
        "/Volumes/retail/silver/files": notebook.tmp_path / "silver",
        "/Volumes/retail/gold/files": notebook.tmp_path / "gold",
    }


def test_both_notebooks_in_a_row_give_revenue_per_store(notebook):
    # The first notebook's silver output is the second one's input, as in the real job.
    paths = volumes(notebook)
    notebook.run("notebooks/ingest_orders.py", widgets={"run_date": RUN_DATE}, paths=paths)
    result = notebook.run(
        "notebooks/daily_store_sales.py", widgets={"run_date": RUN_DATE}, paths=paths
    )
    assert_df_equal(
        result["daily_sales"],
        [
            {"store_id": "S01", "store_name": "Harbour Street", "region": "North",
             "orders": 2, "revenue": 21.25},
            {"store_id": "S02", "store_name": "Mill Lane", "region": "North",
             "orders": 2, "revenue": 31.0},
            {"store_id": "S03", "store_name": "Station Road", "region": "South",
             "orders": 1, "revenue": 17.0},
        ],
    )  # fmt: skip
    assert json.loads(result.exit_value) == {"run_date": RUN_DATE, "stores": 3, "revenue": 69.25}
    assert (notebook.tmp_path / "gold" / "daily_store_sales" / "_SUCCESS").is_file()


def test_a_store_without_sales_that_day_is_left_out(notebook):
    # Silver made by hand, to test this notebook on its own.
    silver = make_df(
        [
            {"order_id": "O-1", "store_id": "S02", "product": "oat milk", "quantity": 4,
             "unit_price": 2.5, "order_date": RUN_DATE},
            {"order_id": "O-2", "store_id": "S03", "product": "green tea", "quantity": 1,
             "unit_price": 4.0, "order_date": "2026-11-30"},
        ],
        SILVER_SCHEMA,
    )  # fmt: skip
    silver.write.parquet(str(notebook.tmp_path / "silver" / "orders"))
    result = notebook.run(
        "notebooks/daily_store_sales.py", widgets={"run_date": RUN_DATE}, paths=volumes(notebook)
    )
    assert_df_equal(
        result["daily_sales"],
        [{"store_id": "S02", "orders": 1, "revenue": 10.0}],
        columns=["store_id", "orders", "revenue"],
    )


# Misuse


def test_an_empty_run_date_is_an_error(notebook):
    with pytest.raises(ValueError, match="run_date"):
        notebook.run("notebooks/daily_store_sales.py", paths=volumes(notebook))


def test_writing_gold_where_the_test_did_not_map_it_is_an_error(notebook):
    paths = volumes(notebook)
    notebook.run("notebooks/ingest_orders.py", widgets={"run_date": RUN_DATE}, paths=paths)
    del paths["/Volumes/retail/gold/files"]
    with pytest.raises(PathMappingError, match="/Volumes/retail/gold/files/daily_store_sales"):
        notebook.run("notebooks/daily_store_sales.py", widgets={"run_date": RUN_DATE}, paths=paths)
