"""Local stand-ins for the `dbutils` object that Databricks gives to notebooks."""

import os
from collections.abc import Mapping
from pathlib import Path

from lakepreflight.dbutils.base import Part
from lakepreflight.dbutils.fs import Fs
from lakepreflight.dbutils.library import Library
from lakepreflight.dbutils.notebook import Notebook
from lakepreflight.dbutils.secrets import Secrets
from lakepreflight.dbutils.widgets import Widgets
from lakepreflight.paths import PathMap


class DBUtils(Part):
    """The object that a notebook sees as `dbutils`."""

    def __init__(
        self,
        *,
        widgets: Mapping[str, str] | None = None,
        secrets: Mapping[str, Mapping[str, str]] | None = None,
        paths: Mapping[str, str | os.PathLike[str]] | None = None,
        project: str | os.PathLike[str] | None = None,
    ) -> None:
        """`project` is the user's repository: nothing may be written inside it.
        It is the current folder unless given."""
        self.widgets = Widgets(widgets or {})
        self.secrets = Secrets(secrets or {})
        self.notebook = Notebook()
        self.library = Library()
        self.fs = Fs(PathMap(paths or {}, project=Path.cwd() if project is None else project))
