import pytest

from lakepreflight.dbutils import DBUtils
from lakepreflight.errors import UnsupportedFeatureError


def test_restart_python_is_skipped_with_a_warning_that_says_what_to_do() -> None:
    kept = "still here"
    with pytest.warns(UserWarning) as caught:
        DBUtils().library.restartPython()
    assert kept == "still here"
    assert len(caught) == 1
    message = str(caught[0].message)
    assert "dbutils.library.restartPython() was skipped" in message
    assert "test environment" in message
    assert caught[0].filename == __file__  # points at the caller, not at LakePreflight


def test_restart_python_asks_the_runner_to_clear_variables() -> None:
    library = DBUtils().library
    assert library._restart_requested is False
    with pytest.warns(UserWarning, match="cleared after this cell"):
        library.restartPython()
    assert library._restart_requested is True


# Misuse


def test_restart_python_takes_no_arguments() -> None:
    with pytest.raises(TypeError):
        DBUtils().library.restartPython("now")  # type: ignore[call-arg]


@pytest.mark.parametrize("name", ["install", "installPyPI", "list"])
def test_unsupported_library_call_is_an_error(name: str) -> None:
    with pytest.raises(UnsupportedFeatureError, match=rf"dbutils\.library\.{name}"):
        getattr(DBUtils().library, name)
