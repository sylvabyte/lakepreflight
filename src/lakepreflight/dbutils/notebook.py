"""The stand-in for `dbutils.notebook`, which can stop a notebook early with a result."""

from typing import NoReturn

from lakepreflight.dbutils.base import Part
from lakepreflight.errors import NotebookExit


class Notebook(Part):
    _path = "dbutils.notebook"

    def exit(self, value: object) -> NoReturn:
        # Databricks accepts any value and keeps it as text: 5 becomes "5".
        raise NotebookExit(str(value))
