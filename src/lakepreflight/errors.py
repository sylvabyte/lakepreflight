"""Every error that LakePreflight raises on purpose."""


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
