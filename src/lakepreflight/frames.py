"""Compare DataFrames in tests.

pytest loads LakePreflight's plugin in every test run, so this module must not import
PySpark at the top: only `make_df` and `assert_df_equal` do, when they are called.
"""

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from lakepreflight.session import shared_session

if TYPE_CHECKING:
    from pyspark.sql import DataFrame
    from pyspark.sql.types import StructType

SHOWN = 10  # differences shown at most, so that a big mismatch stays readable
Row = tuple[Any, ...]


def kind(value: object) -> str:
    return type(value).__name__


def frozen(value: object) -> object:
    """A stand-in that can be counted and compared exactly. NaN equals NaN, and values
    of different types, such as 1 and 1.0 or True and 1, stay different."""
    if isinstance(value, float) and math.isnan(value):
        return ("nan",)
    if isinstance(value, Mapping):
        items = ((frozen(key), frozen(item)) for key, item in value.items())
        return ("map", tuple(sorted(items, key=repr)))
    if isinstance(value, (list, tuple)):
        return ("list", tuple(frozen(item) for item in value))
    return (kind(value), value)


def same(a: object, b: object, tolerance: float) -> bool:
    if type(a) is float and type(b) is float and not (math.isnan(a) or math.isnan(b)):
        return a == b or abs(a - b) <= tolerance
    return frozen(a) == frozen(b)


def distance(a: Row, b: Row, tolerance: float) -> float | None:
    """How far apart two rows are, or None if they do not match."""
    if not all(same(x, y, tolerance) for x, y in zip(a, b, strict=True)):
        return None
    gaps = [abs(x - y) for x, y in zip(a, b, strict=True) if type(x) is float and type(y) is float]
    return max((gap for gap in gaps if not math.isnan(gap)), default=0.0)


def shown(value: object, other: object) -> str:
    different = value is not None and other is not None and kind(value) != kind(other)
    return f"{value!r} ({kind(value)})" if different else repr(value)


def differences(a: Row, b: Row, columns: Sequence[str], tolerance: float) -> str:
    return "; ".join(
        f"{column} is {shown(x, y)}, expected {shown(y, x)}"
        for column, x, y in zip(columns, a, b, strict=True)
        if not same(x, y, tolerance)
    )


def as_dict(row: Row, columns: Sequence[str]) -> str:
    return repr(dict(zip(columns, row, strict=True)))


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def unmatched(
    actual: Sequence[Row], expected: Sequence[Row], tolerance: float
) -> tuple[list[Row], list[Row]]:
    """The rows on each side that have no partner on the other. Duplicates count."""
    expected_left = Counter(tuple(map(frozen, row)) for row in expected)
    only_actual = []
    for row in actual:
        key = tuple(map(frozen, row))
        if expected_left[key]:
            expected_left[key] -= 1
        else:
            only_actual.append(row)
    actual_left = Counter(tuple(map(frozen, row)) for row in actual)
    only_expected = []
    for row in expected:
        key = tuple(map(frozen, row))
        if actual_left[key]:
            actual_left[key] -= 1
        else:
            only_expected.append(row)
    if tolerance:
        # After the exact matches, pair each row with the closest one within the tolerance.
        still_expected = []
        for row in only_expected:
            gaps = [
                (gap, i)
                for i, other in enumerate(only_actual)
                if (gap := distance(other, row, tolerance)) is not None
            ]
            if gaps:
                only_actual.pop(min(gaps)[1])
            else:
                still_expected.append(row)
        only_expected = still_expected
    return only_actual, only_expected


def compare_rows(
    actual: Sequence[Row],
    expected: Sequence[Row],
    columns: Sequence[str],
    *,
    ignore_order: bool = True,
    tolerance: float = 0.0,
) -> str | None:
    """Return a short description of how the rows differ, or None if they match."""
    names = ", ".join(map(repr, columns))
    if not ignore_order:
        wrong = [
            f"row {number}: {differences(a, b, columns, tolerance)}"
            for number, (a, b) in enumerate(zip(actual, expected, strict=False), start=1)
            if distance(a, b, tolerance) is None
        ]
        wrong += [
            f"row {n} only in actual: {as_dict(actual[n - 1], columns)}"
            for n in range(len(expected) + 1, len(actual) + 1)
        ]
        wrong += [
            f"row {n} missing from actual: {as_dict(expected[n - 1], columns)}"
            for n in range(len(actual) + 1, len(expected) + 1)
        ]
        if not wrong:
            return None
        more = f"\n  ... and {len(wrong) - SHOWN} more" if len(wrong) > SHOWN else ""
        return (
            f"DataFrames differ in {plural(len(wrong), 'row')}, and row order counts. "
            f"Compared columns: {names}.\n  " + "\n  ".join(wrong[:SHOWN]) + more
        )

    only_actual, only_expected = unmatched(actual, expected, tolerance)
    if not only_actual and not only_expected:
        return None
    lines: list[str] = []
    paired: set[int] = set()
    shown_expected = 0
    # Pair each missing row with the row in actual that agrees on the most columns,
    # so that the message can name the columns that differ.
    for row in only_expected[:SHOWN]:
        scores = [
            (sum(same(x, y, tolerance) for x, y in zip(other, row, strict=True)), -i)
            for i, other in enumerate(only_actual)
            if i not in paired
        ]
        best = max(scores, default=(0, 0))
        shown_expected += 1
        if best[0]:
            other = only_actual[-best[1]]
            paired.add(-best[1])
            where = ", ".join(
                f"{c}={x!r}"
                for c, x, y in zip(columns, other, row, strict=True)
                if same(x, y, tolerance)
            )
            lines.append(f"row where {where}: {differences(other, row, columns, tolerance)}")
        else:
            lines.append(f"missing from actual: {as_dict(row, columns)}")
    for i, row in enumerate(only_actual):
        if i not in paired and len(lines) < SHOWN:
            paired.add(i)
            lines.append(f"only in actual: {as_dict(row, columns)}")

    summary = []
    if only_actual:
        verb = "does" if len(only_actual) == 1 else "do"
        summary.append(f"{plural(len(only_actual), 'row')} in actual {verb} not match")
    if only_expected:
        verb = "is" if len(only_expected) == 1 else "are"
        summary.append(f"{plural(len(only_expected), 'expected row')} {verb} missing")
    rest = []
    extra = len(only_actual) - len(paired)
    if extra:
        rest.append(f"{plural(extra, 'more row')} in actual")
    if len(only_expected) > shown_expected:
        rest.append(f"{len(only_expected) - shown_expected} more expected")
    more = f"\n  ... and {' and '.join(rest)}, not shown" if rest else ""
    return (
        f"DataFrames differ: {', and '.join(summary)}. Compared columns: {names}; "
        "row order ignored.\n  " + "\n  ".join(lines) + more
    )


def check_arguments(columns: Sequence[str] | None, tolerance: float) -> None:
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)):
        raise TypeError(f"tolerance must be a number, not {tolerance!r}.")
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError(f"tolerance must be 0 or more, not {tolerance!r}.")
    if columns is None:
        return
    if isinstance(columns, str) or not isinstance(columns, Sequence):
        raise TypeError(
            f"columns must be a list of column names, such as ['store', 'total'], not {columns!r}."
        )
    if not columns:
        raise ValueError("columns must name at least one column.")
    if not all(isinstance(name, str) for name in columns):
        raise TypeError(f"columns must hold only column names, not {columns!r}.")
    if len(set(columns)) != len(columns):
        raise ValueError(f"columns names a column twice: {columns!r}.")


def make_df(
    rows: Sequence[Mapping[str, Any]], schema: "str | StructType | None" = None
) -> "DataFrame":
    """A DataFrame holding `rows`, a list of dictionaries or Rows.

    `schema` is DDL text, such as "store string, total double", or a StructType.
    Without it, the columns follow the first row and Spark infers their types.
    The DataFrame belongs to the active session: during a notebook run that is the
    run's own session, and otherwise the shared local session.
    """
    from pyspark.sql import Row as SparkRow
    from pyspark.sql import SparkSession
    from pyspark.sql.types import StructType

    # A Row is a tuple, so it must be checked before tuples are refused.
    if not isinstance(rows, (list, tuple)) or not all(
        isinstance(row, (SparkRow, Mapping)) for row in rows
    ):
        raise TypeError(
            "rows must be a list of dictionaries, such as "
            f"[{{'store': 'NORTH', 'total': 14.5}}], not {kind(rows)}."
        )
    if schema is not None and not isinstance(schema, (str, StructType)):
        raise TypeError(
            "schema must be DDL text, such as 'store string, total double', "
            f"or a StructType, not {kind(schema)}."
        )
    given = [row.asDict() if isinstance(row, SparkRow) else dict(row) for row in rows]
    spark = SparkSession.getActiveSession() or shared_session()
    if isinstance(schema, str):
        schema = spark.createDataFrame([], schema).schema

    if schema is not None:
        names, source = schema.fieldNames(), "the schema has"
    elif given:
        names, source = list(given[0]), "row 1 has"
    else:
        raise ValueError(
            "make_df got no rows and no schema, so it cannot tell the columns. "
            "Pass a schema, such as 'store string, total double'."
        )
    for number, row in enumerate(given, start=1):
        if set(row) != set(names):
            raise ValueError(
                f"row {number} has the columns {', '.join(map(repr, row))}, "
                f"but {source} {', '.join(map(repr, names))}."
            )
    if schema is None:
        for name in names:
            if all(row[name] is None for row in given):
                raise ValueError(
                    f"column {name!r} holds only nulls, so Spark cannot infer its type. "
                    "Pass a schema, such as 'store string, qty bigint'."
                )
    data = [tuple(row[name] for name in names) for row in given]
    return spark.createDataFrame(data, schema if schema is not None else names)


def assert_df_equal(
    actual: Any,
    expected: Any,
    *,
    columns: Sequence[str] | None = None,
    ignore_order: bool = True,
    tolerance: float = 0.0,
) -> None:
    """Fail with a short difference unless `actual` holds the `expected` rows.

    `expected` is a DataFrame, or a list of dictionaries or Rows. Row order is ignored
    unless `ignore_order=False`, and duplicate rows and nulls count. Values must have the
    same type, and an expected DataFrame must have the same column types. `columns` picks
    the columns to compare; without it, both sides must have the same columns.
    `tolerance` allows that much difference between floats, but not inside arrays,
    maps or structs.
    """
    __tracebackhide__ = True  # pytest then shows the test's line, not this function
    check_arguments(columns, tolerance)
    from pyspark.sql import DataFrame
    from pyspark.sql import Row as SparkRow
    from pyspark.sql import functions as F

    if not isinstance(actual, DataFrame):
        raise TypeError(f"actual must be a DataFrame, not {kind(actual)}.")
    expected_types: dict[str, str] | None = None
    if isinstance(expected, DataFrame):
        expected_types = dict(expected.dtypes)
        given = expected.columns
        rows = [row.asDict(recursive=True) for row in expected.collect()]
    elif isinstance(expected, (list, tuple)) and all(
        isinstance(row, SparkRow) or isinstance(row, Mapping) for row in expected
    ):
        rows = [
            row.asDict(recursive=True) if isinstance(row, SparkRow) else dict(row)
            for row in expected
        ]
        given = list(rows[0]) if rows else actual.columns
    else:
        raise TypeError(
            "expected must be a DataFrame or a list of dictionaries, such as "
            f"[{{'store': 'NORTH', 'total': 14.5}}], not {kind(expected)}."
        )

    if columns is None:
        only_actual = [c for c in actual.columns if c not in given]
        only_expected = [c for c in given if c not in actual.columns]
        if only_actual or only_expected:
            raise AssertionError(
                "DataFrames have different columns: "
                f"only in actual: {', '.join(map(repr, only_actual)) or 'none'}; "
                f"only in expected: {', '.join(map(repr, only_expected)) or 'none'}. "
                "Pass columns=[...] to compare only some of them."
            )
        wanted = list(given)
    else:
        wanted = list(columns)
        for name in wanted:
            if name not in actual.columns:
                raise AssertionError(
                    f"actual has no column {name!r}. "
                    f"Its columns: {', '.join(map(repr, actual.columns))}."
                )
            if expected_types is not None and name not in expected_types:
                raise AssertionError(
                    f"expected has no column {name!r}. Its columns: {', '.join(map(repr, given))}."
                )
    if expected_types is None:
        for number, row in enumerate(rows, start=1):
            if set(row) != set(wanted):
                raise ValueError(
                    f"expected row {number} has the columns {', '.join(map(repr, row))}, "
                    f"but the compared columns are {', '.join(map(repr, wanted))}."
                )
    else:
        actual_types = dict(actual.dtypes)
        wrong = [
            f"column {name!r} is {actual_types[name]} in actual, {expected_types[name]} in expected"
            for name in wanted
            if actual_types[name] != expected_types[name]
        ]
        if wrong:
            raise AssertionError(
                "DataFrames have different column types: " + "; ".join(wrong) + "."
            )

    # Backticks, so that a name with a dot in it is not read as a field inside a struct.
    picked = actual.select(*(F.col("`" + name.replace("`", "``") + "`") for name in wanted))
    actual_rows = [tuple(row.asDict(recursive=True).values()) for row in picked.collect()]
    expected_rows = [tuple(row[name] for name in wanted) for row in rows]
    message = compare_rows(
        actual_rows, expected_rows, wanted, ignore_order=ignore_order, tolerance=tolerance
    )
    if message:
        raise AssertionError(message)
