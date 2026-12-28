"""The stand-in for `dbutils.widgets`, which gives a notebook its input values."""

from collections.abc import Mapping, Sequence

from lakepreflight.dbutils.base import Part
from lakepreflight.errors import WidgetError


def check_string(name: str, value: object) -> None:
    if not isinstance(value, str):
        raise WidgetError(
            f"Widget {name!r}: the value must be a string, not {value!r}. "
            "Databricks widgets hold only text."
        )


def check_choice(name: str, value: str, choices: Sequence[str], several: bool) -> None:
    """Raise unless the value is a choice or, for `several`, a comma-separated list of them."""
    if value in choices or (several and all(part in choices for part in value.split(","))):
        return
    raise WidgetError(
        f"Widget {name!r}: {value!r} is not one of its choices: {', '.join(map(repr, choices))}."
    )


class Widgets(Part):
    """Widget values. Those supplied by the test win over the notebook's defaults."""

    _path = "dbutils.widgets"

    # The argument names below, such as `defaultValue`, are the ones Databricks uses.

    def __init__(self, supplied: Mapping[str, str]) -> None:
        for name, value in supplied.items():
            check_string(name, value)
        self._supplied = dict(supplied)
        self._values = dict(supplied)
        self._used: set[str] = set()  # names the notebook defined or read

    def text(self, name: str, defaultValue: str, label: str | None = None) -> None:
        check_string(name, defaultValue)
        self._used.add(name)
        # Defining a widget again replaces its default, as Databricks does.
        self._values[name] = self._supplied.get(name, defaultValue)

    def dropdown(
        self, name: str, defaultValue: str, choices: Sequence[str], label: str | None = None
    ) -> None:
        self._define_with_choices(name, defaultValue, choices)

    def combobox(
        self, name: str, defaultValue: str, choices: Sequence[str], label: str | None = None
    ) -> None:
        self._define_with_choices(name, defaultValue, choices, free_text=True)

    def multiselect(
        self, name: str, defaultValue: str, choices: Sequence[str], label: str | None = None
    ) -> None:
        self._define_with_choices(name, defaultValue, choices, several=True)

    def get(self, name: str) -> str:
        self._check_defined(name)
        self._used.add(name)
        return self._values[name]

    def getAll(self) -> dict[str, str]:
        self._used.update(self._values)
        return dict(self._values)

    def remove(self, name: str) -> None:
        self._check_defined(name)
        del self._values[name]

    def removeAll(self) -> None:
        self._values.clear()

    # Not part of Databricks' dbutils, so its name starts with "_".
    def _never_used(self) -> list[str]:
        """Names the test gave values for that the notebook never defined or read."""
        return [name for name in self._supplied if name not in self._used]

    def _define_with_choices(
        self,
        name: str,
        default: str,
        choices: Sequence[str],
        *,
        several: bool = False,
        free_text: bool = False,
    ) -> None:
        is_list = isinstance(choices, (list, tuple)) and len(choices) > 0
        if not is_list or not all(isinstance(choice, str) for choice in choices):
            raise WidgetError(
                f"Widget {name!r}: the choices must be a list of strings, not {choices!r}."
            )
        check_string(name, default)
        if not free_text:
            # Only the default must be a choice: Databricks accepts any job parameter value.
            check_choice(name, default, choices, several)
        self.text(name, default)

    def _check_defined(self, name: str) -> None:
        if name not in self._values:
            known = ", ".join(map(repr, self._values)) or "none"
            raise WidgetError(
                f"Widget {name!r} does not exist. Define it in the notebook or supply a value "
                f"in the test. Widgets that exist: {known}."
            )
