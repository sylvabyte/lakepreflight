"""The comparison rules of assert_df_equal, on plain rows, without Spark."""

import math
from decimal import Decimal

import pytest

from lakepreflight.frames import assert_df_equal, compare_rows

COLUMNS = ["store", "total"]


def test_equal_rows_in_any_order_match() -> None:
    rows = [("NORTH", 14.5), ("SOUTH", 6.0)]
    assert compare_rows(rows, list(reversed(rows)), COLUMNS) is None


def test_no_rows_on_either_side_match() -> None:
    assert compare_rows([], [], COLUMNS) is None


def test_a_wrong_value_names_the_row_and_the_column() -> None:
    message = compare_rows(
        [("NORTH", 14.0), ("SOUTH", 6.0)], [("NORTH", 14.5), ("SOUTH", 6.0)], COLUMNS
    )
    assert message is not None
    assert "1 row in actual does not match" in message
    assert "row where store='NORTH': total is 14.0, expected 14.5" in message


def test_rows_only_on_one_side_are_listed() -> None:
    message = compare_rows([("EAST", 1.0)], [("WEST", 2.0)], COLUMNS)
    assert message is not None
    assert "only in actual: {'store': 'EAST', 'total': 1.0}" in message
    assert "missing from actual: {'store': 'WEST', 'total': 2.0}" in message


def test_row_order_counts_when_asked() -> None:
    rows = [("NORTH", 14.5), ("SOUTH", 6.0)]
    assert compare_rows(rows, rows, COLUMNS, ignore_order=False) is None
    message = compare_rows(rows, list(reversed(rows)), COLUMNS, ignore_order=False)
    assert message is not None
    assert "row 1: store is 'NORTH', expected 'SOUTH'" in message
    assert "row order counts" in message


def test_ordered_comparison_reports_extra_and_missing_rows() -> None:
    message = compare_rows([("A", 1.0)], [("A", 1.0), ("B", 2.0)], COLUMNS, ignore_order=False)
    assert message is not None
    assert "row 2 missing from actual: {'store': 'B', 'total': 2.0}" in message


def test_duplicate_rows_must_appear_as_often() -> None:
    assert compare_rows([("A", 1), ("A", 1)], [("A", 1), ("A", 1)], COLUMNS) is None
    message = compare_rows([("A", 1), ("A", 1), ("B", 2)], [("A", 1), ("B", 2), ("B", 2)], COLUMNS)
    assert message is not None
    assert "only in actual: {'store': 'A', 'total': 1}" in message
    assert "missing from actual: {'store': 'B', 'total': 2}" in message


def test_nulls_match_only_nulls() -> None:
    assert compare_rows([("A", None)], [("A", None)], COLUMNS) is None
    message = compare_rows([("A", None)], [("A", 0)], COLUMNS)
    assert message is not None
    assert "total is None, expected 0" in message


def test_nan_matches_nan() -> None:
    assert compare_rows([("A", math.nan)], [("A", math.nan)], COLUMNS) is None


@pytest.mark.parametrize(
    ("actual", "expected", "shown"),
    [
        (14, 14.0, "total is 14 (int), expected 14.0 (float)"),
        (True, 1, "total is True (bool), expected 1 (int)"),
        (Decimal("6.0"), 6.0, "total is Decimal('6.0') (Decimal), expected 6.0 (float)"),
    ],
)
def test_values_of_different_types_do_not_match(
    actual: object, expected: object, shown: str
) -> None:
    message = compare_rows([("A", actual)], [("A", expected)], COLUMNS)
    assert message is not None
    assert shown in message


def test_tolerance_allows_small_float_differences() -> None:
    assert compare_rows([("A", 14.5000001)], [("A", 14.5)], COLUMNS, tolerance=1e-6) is None
    message = compare_rows([("A", 14.6)], [("A", 14.5)], COLUMNS, tolerance=1e-6)
    assert message is not None
    assert "total is 14.6, expected 14.5" in message


def test_tolerance_is_only_for_floats() -> None:
    assert compare_rows([("A", 1)], [("A", 2)], COLUMNS, tolerance=5.0) is not None
    assert compare_rows([("A", Decimal("1.0"))], [("A", Decimal("1.1"))], COLUMNS, tolerance=5.0)


def test_tolerance_pairs_each_row_with_the_closest_one() -> None:
    # Pairing 0.1 with 0.0 first would leave 0.0 and 0.15, which are too far apart.
    actual = [("A", 0.0), ("A", 0.15)]
    expected = [("A", 0.1), ("A", 0.0)]
    assert compare_rows(actual, expected, COLUMNS, tolerance=0.1) is None


def test_nested_values_are_compared_exactly() -> None:
    columns = ["store", "items"]
    nested = [("A", [{"sku": "x", "qty": 1}, {"sku": "y", "qty": 2}])]
    assert (
        compare_rows(nested, [("A", [{"sku": "x", "qty": 1}, {"sku": "y", "qty": 2}])], columns)
        is None
    )
    assert compare_rows(nested, [("A", [{"sku": "x", "qty": 1}, {"sku": "y", "qty": 3}])], columns)


def test_a_long_difference_is_cut_short() -> None:
    actual = [(f"S{i}", float(i)) for i in range(25)]
    expected = [(f"S{i}", float(i) + 0.5) for i in range(25)]
    message = compare_rows(actual, expected, COLUMNS)
    assert message is not None
    assert "25 rows in actual do not match" in message
    assert message.count("row where") == 10
    assert "and 15 more" in message
    assert message.endswith("... and 15 more rows in actual and 15 more expected, not shown")


def test_the_cut_short_note_counts_one_row_in_the_singular() -> None:
    actual = [(f"S{i}", 1.0) for i in range(11)]
    message = compare_rows(actual, [], COLUMNS)
    assert message is not None
    assert message.count("only in actual") == 10
    assert message.endswith("... and 1 more row in actual, not shown")


# Misuse


@pytest.mark.parametrize("tolerance", [-0.1, math.nan, math.inf, "0.1", True])
def test_tolerance_must_be_a_number_of_zero_or_more(tolerance: object) -> None:
    with pytest.raises((TypeError, ValueError), match="tolerance"):
        assert_df_equal(object(), [], tolerance=tolerance)  # type: ignore[arg-type]


@pytest.mark.parametrize("columns", ["store", ["store", "store"], ["store", 7], []])
def test_columns_must_be_a_list_of_different_names(columns: object) -> None:
    with pytest.raises((TypeError, ValueError), match="columns"):
        assert_df_equal(object(), [], columns=columns)  # type: ignore[arg-type]


def test_make_df_can_be_imported_from_the_package() -> None:
    from lakepreflight import make_df
    from lakepreflight.frames import make_df as original

    assert make_df is original


def test_assert_df_equal_can_be_imported_from_the_package() -> None:
    import lakepreflight

    assert lakepreflight.assert_df_equal is assert_df_equal
