"""The stand-in for `dbutils.library`, which skips the restart that follows an install."""

import warnings

from lakepreflight.dbutils.base import Part


class Library(Part):
    _path = "dbutils.library"

    def restartPython(self) -> None:
        warnings.warn(
            "dbutils.library.restartPython() was skipped, so Python variables keep their values. "
            "Install the packages this notebook needs in your test environment.",
            stacklevel=2,
        )
