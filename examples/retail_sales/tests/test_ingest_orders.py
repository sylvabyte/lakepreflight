"""Tests for notebooks/ingest_orders.py, which turns one day of raw orders into silver."""

import pytest

from lakepreflight import assert_df_equal
from lakepreflight.errors import PathMappingError

RUN_DATE = "2026-12-01"


def volumes(notebook):
    """Where the notebook's volumes are on this computer during the test."""
    return {
        "/Volumes/retail/raw": "tests/data",  # committed test data, read only
        "/Volumes/retail/silver/files": notebook.tmp_path / "silver",
    }


def test_keeps_only_the_days_real_sales(notebook):
    result = notebook.run(
        "notebooks/ingest_orders.py", widgets={"run_date": RUN_DATE}, paths=volumes(notebook)
    )
    # O-1006 and O-1007 have no real quantity, and O-1008 and O-1009 are from the next day.
    assert_df_equal(
        result["orders"],
        [
            {"order_id": "O-1001", "store_id": "S01", "quantity": 2},
            {"order_id": "O-1002", "store_id": "S01", "quantity": 1},
            {"order_id": "O-1003", "store_id": "S02", "quantity": 3},
            {"order_id": "O-1004", "store_id": "S02", "quantity": 2},
            {"order_id": "O-1005", "store_id": "S03", "quantity": 4},
        ],
        columns=["order_id", "store_id", "quantity"],
    )
    assert result.exit_value == "5"


def test_writes_silver_to_the_tests_own_folder(notebook):
    notebook.run(
        "notebooks/ingest_orders.py", widgets={"run_date": RUN_DATE}, paths=volumes(notebook)
    )
    assert (notebook.tmp_path / "silver" / "orders" / "_SUCCESS").is_file()


# Misuse


def test_an_empty_run_date_is_an_error(notebook):
    with pytest.raises(ValueError, match="run_date"):
        notebook.run("notebooks/ingest_orders.py", paths=volumes(notebook))


def test_a_volume_the_test_did_not_map_is_an_error(notebook):
    only_silver = {"/Volumes/retail/silver/files": notebook.tmp_path / "silver"}
    with pytest.raises(PathMappingError, match="/Volumes/retail/raw/landing/orders"):
        notebook.run(
            "notebooks/ingest_orders.py", widgets={"run_date": RUN_DATE}, paths=only_silver
        )
