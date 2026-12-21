from typing import Any

import pytest

from lakepreflight.dbutils import DBUtils
from lakepreflight.errors import LakePreflightError, NotebookExit, UnsupportedFeatureError


def test_exit_stops_the_code_and_carries_the_value() -> None:
    steps = []
    with pytest.raises(NotebookExit) as stop:
        steps.append("before")
        DBUtils().notebook.exit("ok")
        steps.append("after")
    assert steps == ["before"]
    assert stop.value.value == "ok"


@pytest.mark.parametrize("value", ["", '{"rows": 3}'])
def test_exit_value_is_kept_exactly(value: str) -> None:
    with pytest.raises(NotebookExit) as stop:
        DBUtils().notebook.exit(value=value)
    assert stop.value.value == value


def test_error_handling_in_a_notebook_does_not_swallow_the_exit() -> None:
    with pytest.raises(NotebookExit):
        try:
            DBUtils().notebook.exit("ok")
        except Exception:
            pytest.fail("`except Exception` caught the exit")


def test_exit_is_not_an_error() -> None:
    # A successful exit must not be mistaken for a failure by `except LakePreflightError`.
    assert not issubclass(NotebookExit, LakePreflightError)


# Misuse


@pytest.mark.parametrize("value", [5, None, {"rows": 3}])
def test_exit_value_that_is_not_a_string_is_an_error_that_says_what_to_do(value: Any) -> None:
    with pytest.raises(UnsupportedFeatureError, match=r"dbutils\.notebook\.exit.*str\(\)"):
        DBUtils().notebook.exit(value)


@pytest.mark.parametrize("name", ["run", "getContext", "entry_point"])
def test_unsupported_notebook_call_is_an_error(name: str) -> None:
    with pytest.raises(UnsupportedFeatureError, match=rf"dbutils\.notebook\.{name}"):
        getattr(DBUtils().notebook, name)
