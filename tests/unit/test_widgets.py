from typing import Any

import pytest

from lakepreflight.dbutils import DBUtils
from lakepreflight.errors import LakePreflightError, UnsupportedFeatureError, WidgetError

WITH_CHOICES = ["dropdown", "combobox", "multiselect"]
FIXED_CHOICES = ["dropdown", "multiselect"]  # a combobox also accepts free text


def test_text_widget_gives_its_default() -> None:
    widgets = DBUtils().widgets
    widgets.text("run_date", "2026-12-01", "Run date")
    assert widgets.get("run_date") == "2026-12-01"


@pytest.mark.parametrize("kind", WITH_CHOICES)
def test_widget_with_choices_gives_its_default(kind: str) -> None:
    widgets = DBUtils().widgets
    getattr(widgets, kind)("store", "north", ["north", "south"], "Store")
    assert widgets.get("store") == "north"


def test_widgets_accept_the_argument_names_that_databricks_uses() -> None:
    widgets = DBUtils().widgets
    widgets.text(name="run_date", defaultValue="2026-12-01", label="Run date")
    for kind in WITH_CHOICES:
        getattr(widgets, kind)(name=kind, defaultValue="a", choices=["a", "b"], label="Pick")
    assert widgets.getAll() == {
        "run_date": "2026-12-01",
        "dropdown": "a",
        "combobox": "a",
        "multiselect": "a",
    }


def test_value_from_the_test_wins_over_the_default() -> None:
    widgets = DBUtils(widgets={"run_date": "2026-12-05", "store": "south"}).widgets
    widgets.text("run_date", "")
    widgets.dropdown("store", "north", ["north", "south"])
    assert widgets.getAll() == {"run_date": "2026-12-05", "store": "south"}


def test_value_from_the_test_needs_no_definition_in_the_notebook() -> None:
    assert DBUtils(widgets={"run_date": "2026-12-05"}).widgets.get("run_date") == "2026-12-05"


def test_defining_a_widget_again_uses_the_new_default() -> None:
    widgets = DBUtils().widgets
    widgets.text("store", "north")
    widgets.text("store", "south")
    assert widgets.get("store") == "south"


@pytest.mark.parametrize("kind", WITH_CHOICES)
def test_defining_a_widget_again_uses_the_new_default_and_choices(kind: str) -> None:
    widgets = DBUtils().widgets
    getattr(widgets, kind)("store", "north", ["north", "south"])
    getattr(widgets, kind)("store", "west", ["west", "east"])
    assert widgets.get("store") == "west"


def test_value_from_the_test_still_wins_when_a_widget_is_defined_again() -> None:
    widgets = DBUtils(widgets={"store": "east"}).widgets
    widgets.text("store", "north")
    widgets.text("store", "south")
    assert widgets.get("store") == "east"


def test_multiselect_value_can_hold_several_choices() -> None:
    widgets = DBUtils(widgets={"stores": "north,south"}).widgets
    widgets.multiselect("stores", "east", ["north", "south", "east"])
    assert widgets.get("stores") == "north,south"


def test_multiselect_choice_may_contain_a_comma() -> None:
    widgets = DBUtils().widgets
    widgets.multiselect("city", "Paris, France", ["Paris, France", "Rome, Italy"])
    assert widgets.get("city") == "Paris, France"


def test_combobox_accepts_a_value_outside_its_choices() -> None:
    widgets = DBUtils(widgets={"store": "west"}).widgets
    widgets.combobox("store", "north", ["north", "south"])
    assert widgets.get("store") == "west"


# Contract: widgets_outside_choices, checked on Databricks on 2026-12-25. A job parameter
# outside a dropdown's or multiselect's choices is accepted, so a value from the test is too.
@pytest.mark.parametrize("kind", FIXED_CHOICES)
def test_value_from_the_test_outside_the_choices_is_accepted(kind: str) -> None:
    widgets = DBUtils(widgets={"store": "west"}).widgets
    getattr(widgets, kind)("store", "north", ["north", "south"])
    assert widgets.get("store") == "west"


# Contract: widgets_parameter_any_text, checked on Databricks on 2026-12-27. An empty job
# parameter is accepted for both kinds, and two choices for a dropdown.
@pytest.mark.parametrize(
    ("kind", "value"),
    [("dropdown", ""), ("dropdown", "north,south"), ("multiselect", "")],
)
def test_any_text_from_the_test_is_accepted(kind: str, value: str) -> None:
    widgets = DBUtils(widgets={"store": value}).widgets
    getattr(widgets, kind)("store", "north", ["north", "south"])
    assert widgets.get("store") == value


def test_changing_the_result_of_get_all_does_not_change_the_widgets() -> None:
    widgets = DBUtils(widgets={"store": "north"}).widgets
    widgets.getAll()["store"] = "south"
    assert widgets.get("store") == "north"


def test_two_dbutils_objects_do_not_share_widgets() -> None:
    supplied = {"store": "north"}
    first, second = DBUtils(widgets=supplied), DBUtils(widgets=supplied)
    first.widgets.text("run_date", "")
    first.widgets.remove("store")
    assert second.widgets.getAll() == supplied == {"store": "north"}


@pytest.mark.parametrize("supplied", [{}, {"store": "south"}])
def test_removed_widget_is_gone_until_it_is_defined_again(supplied: dict[str, str]) -> None:
    widgets = DBUtils(widgets=supplied).widgets
    widgets.text("store", "north")
    widgets.remove("store")
    with pytest.raises(WidgetError):
        widgets.get("store")
    widgets.text("store", "north")
    assert widgets.get("store") == supplied.get("store", "north")


def test_remove_all() -> None:
    widgets = DBUtils(widgets={"store": "south"}).widgets
    widgets.text("run_date", "")
    widgets.removeAll()
    assert widgets.getAll() == {}


# Misuse


def test_undefined_widget_is_an_error_that_says_what_to_do() -> None:
    widgets = DBUtils(widgets={"run_date": "2026-12-05"}).widgets
    with pytest.raises(WidgetError) as error:
        widgets.get("run_dat")
    assert "'run_dat'" in str(error.value)
    assert "'run_date'" in str(error.value)  # lists what exists, to make typos easy to spot


def test_removing_an_undefined_widget_is_an_error() -> None:
    with pytest.raises(WidgetError, match="'store'"):
        DBUtils().widgets.remove("store")


@pytest.mark.parametrize("value", [5, None, True, ["north"]])
def test_value_from_the_test_must_be_a_string(value: Any) -> None:
    with pytest.raises(WidgetError, match=r"'store'.*string"):
        DBUtils(widgets={"store": value})


@pytest.mark.parametrize("supplied", [{}, {"count": "5"}])
def test_default_must_be_a_string(supplied: dict[str, str]) -> None:
    default: Any = 5
    with pytest.raises(WidgetError, match=r"'count'.*string"):
        DBUtils(widgets=supplied).widgets.text("count", default)


@pytest.mark.parametrize("kind", WITH_CHOICES)
@pytest.mark.parametrize("choices", [[1, 2], [], "1", None])
def test_choices_must_be_a_list_of_strings(kind: str, choices: Any) -> None:
    with pytest.raises(WidgetError, match=r"'count'.*list of strings"):
        getattr(DBUtils().widgets, kind)("count", "1", choices)


@pytest.mark.parametrize("kind", FIXED_CHOICES)
@pytest.mark.parametrize("supplied", [{}, {"store": "north"}])
def test_default_outside_the_choices_is_an_error(kind: str, supplied: dict[str, str]) -> None:
    widgets = DBUtils(widgets=supplied).widgets
    with pytest.raises(WidgetError, match=r"'west'.*'north', 'south'"):
        getattr(widgets, kind)("store", "west", ["north", "south"])


def test_unsupported_widget_call_is_an_error() -> None:
    with pytest.raises(UnsupportedFeatureError, match=r"dbutils\.widgets\.getArgument"):
        DBUtils().widgets.getArgument("store")


def test_widget_error_can_be_caught_as_a_lakepreflight_error() -> None:
    assert issubclass(WidgetError, LakePreflightError)


# Values the test supplied that the notebook never used, so the runner can warn about them.


def test_supplied_value_the_notebook_never_uses_is_reported() -> None:
    widgets = DBUtils(widgets={"run_dat": "2026-12-01", "store": "south"}).widgets
    widgets.text("run_date", "")
    widgets.get("run_date")
    assert widgets._never_used() == ["run_dat", "store"]  # in the order the test gave them


@pytest.mark.parametrize("kind", ["text", *WITH_CHOICES])
def test_defining_a_widget_uses_its_value(kind: str) -> None:
    widgets = DBUtils(widgets={"store": "north"}).widgets
    if kind == "text":
        widgets.text("store", "")
    else:
        getattr(widgets, kind)("store", "north", ["north", "south"])
    assert widgets._never_used() == []


def test_reading_a_widget_without_defining_it_uses_its_value() -> None:
    widgets = DBUtils(widgets={"run_date": "2026-12-01"}).widgets
    widgets.get("run_date")
    assert widgets._never_used() == []


def test_get_all_uses_every_value() -> None:
    widgets = DBUtils(widgets={"run_date": "2026-12-01", "store": "north"}).widgets
    widgets.getAll()
    assert widgets._never_used() == []


def test_widgets_defined_only_by_the_notebook_are_not_reported() -> None:
    widgets = DBUtils().widgets
    widgets.text("store", "north")
    assert widgets._never_used() == []


# Misuse


def test_reading_a_missing_widget_does_not_use_a_supplied_value() -> None:
    widgets = DBUtils(widgets={"run_dat": "2026-12-01"}).widgets
    with pytest.raises(WidgetError):
        widgets.get("run_date")
    assert widgets._never_used() == ["run_dat"]


def test_never_used_is_not_part_of_dbutils_for_notebooks() -> None:
    with pytest.raises(UnsupportedFeatureError, match=r"dbutils\.widgets\.never_used"):
        DBUtils().widgets.never_used()
