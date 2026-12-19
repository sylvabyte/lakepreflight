"""Every error that LakePreflight raises on purpose."""


class LakePreflightError(Exception):
    """Base class, so one `except` can catch them all."""


class NotebookFormatError(LakePreflightError):
    """The file is not a Databricks notebook exported as a `.py` source file."""
