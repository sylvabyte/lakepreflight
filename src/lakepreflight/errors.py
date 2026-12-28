"""Every exception and warning that LakePreflight raises on purpose."""


class LakePreflightError(Exception):
    """Base class, so one `except` can catch them all."""


class NotebookFormatError(LakePreflightError):
    """The file is not a Databricks notebook exported as a `.py` source file."""


class UnsupportedFeatureError(LakePreflightError):
    """The notebook uses a Databricks feature that LakePreflight cannot run."""


class WidgetError(LakePreflightError):
    """A widget does not exist, or was given a value it cannot have."""


class SecretError(LakePreflightError):
    """A secret scope or key does not exist, or the test supplied it in the wrong form."""


class NotebookExit(BaseException):
    """Not an error: `dbutils.notebook.exit` raises it to stop the notebook.

    It is a `BaseException` so that `except Exception` in a notebook does not catch it.
    """

    def __init__(self, value: str) -> None:
        super().__init__(value)
        self.value = value


class PathMappingError(LakePreflightError):
    """A path has no local mapping, or a write would land somewhere it must not."""


class FileSystemError(LakePreflightError):
    """A `dbutils.fs` call cannot be done, for example because a file does not exist."""


class SessionError(LakePreflightError):
    """The local Spark session cannot be used safely, for example because of where it writes."""


class LakePreflightWarning(UserWarning):
    """Something in a test is probably a mistake, such as a widget name with a typo.

    Make it an error with `-W error::lakepreflight.errors.LakePreflightWarning`.
    """
