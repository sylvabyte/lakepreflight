"""Local stand-ins for the `dbutils` object that Databricks gives to notebooks."""

from collections.abc import Mapping

from lakepreflight.dbutils.base import Part
from lakepreflight.dbutils.library import Library
from lakepreflight.dbutils.notebook import Notebook
from lakepreflight.dbutils.secrets import Secrets
from lakepreflight.dbutils.widgets import Widgets


class DBUtils(Part):
    """The object that a notebook sees as `dbutils`."""

    def __init__(
        self,
        *,
        widgets: Mapping[str, str] | None = None,
        secrets: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:
        self.widgets = Widgets(widgets or {})
        self.secrets = Secrets(secrets or {})
        self.notebook = Notebook()
        self.library = Library()
