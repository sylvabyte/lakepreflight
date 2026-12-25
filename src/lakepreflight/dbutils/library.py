"""The stand-in for `dbutils.library`, which skips the restart that follows an install."""

import warnings

from lakepreflight.dbutils.base import Part


class Library(Part):
    _path = "dbutils.library"

    def __init__(self) -> None:
        # Read by the runner, which clears the notebook's variables after the cell.
        self._restart_requested = False

    def restartPython(self) -> None:
        self._restart_requested = True
        warnings.warn(
            "dbutils.library.restartPython() was skipped, so no packages are reloaded. As on "
            "Databricks, the notebook's Python variables are cleared after this cell. "
            "Install the packages this notebook needs in your test environment.",
            stacklevel=2,
        )
