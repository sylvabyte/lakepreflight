import copy

import pytest

from lakepreflight.dbutils import DBUtils
from lakepreflight.errors import UnsupportedFeatureError


@pytest.mark.parametrize("name", ["credentials", "data", "help", "jobs", "widgetz"])
def test_unsupported_part_is_an_error_that_says_what_to_do(name: str) -> None:
    with pytest.raises(UnsupportedFeatureError) as error:
        getattr(DBUtils(), name)
    assert f"dbutils.{name} is not supported" in str(error.value)
    assert "Databricks workspace" in str(error.value)


def test_unsupported_call_stops_at_the_first_unknown_name() -> None:
    with pytest.raises(UnsupportedFeatureError, match=r"dbutils\.jobs is not supported"):
        DBUtils().jobs.taskValues.set(key="rows", value=3)


def test_asking_whether_an_unsupported_part_exists_is_also_an_error() -> None:
    # Returning False would let a notebook skip the code without anyone noticing.
    with pytest.raises(UnsupportedFeatureError):
        hasattr(DBUtils(), "credentials")


def test_python_can_still_look_for_its_own_special_names() -> None:
    # Python and tools such as IPython probe objects for these and expect an ordinary "no".
    dbutils = DBUtils()
    assert not hasattr(dbutils, "__wrapped__")
    assert not hasattr(dbutils, "_repr_html_")
    assert isinstance(copy.copy(dbutils), DBUtils)
