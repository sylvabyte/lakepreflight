"""The stand-in for `dbutils.notebook`, which can stop a notebook early with a result."""

from typing import NoReturn

from lakepreflight.dbutils.base import Part
from lakepreflight.errors import NotebookExit, UnsupportedFeatureError


class Notebook(Part):
    _path = "dbutils.notebook"

    def exit(self, value: str) -> NoReturn:
        if not isinstance(value, str):
            raise UnsupportedFeatureError(
                f"dbutils.notebook.exit needs a string, not {type(value).__name__}. "
                "Convert the value first, for example with str() or json.dumps()."
            )
        raise NotebookExit(value)
