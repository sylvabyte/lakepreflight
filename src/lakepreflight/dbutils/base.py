"""What `dbutils` and each of its parts have in common."""

from typing import NoReturn

from lakepreflight.errors import UnsupportedFeatureError


class Part:
    """A piece of `dbutils` where any name that is not defined raises a clear error."""

    _path = "dbutils"  # how a notebook writes it, for error messages

    # Python calls this only when the normal lookup finds nothing.
    def __getattr__(self, name: str) -> NoReturn:
        if name.startswith("_"):
            # Python and other tools look for such names and need the usual error.
            raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")
        raise UnsupportedFeatureError(
            f"{self._path}.{name} is not supported. Move the code that uses it out of this "
            "notebook, or test it in a Databricks workspace."
        )
