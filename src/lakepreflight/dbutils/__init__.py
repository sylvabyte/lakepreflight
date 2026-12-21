"""Local stand-ins for the `dbutils` object that Databricks gives to notebooks."""

from lakepreflight.dbutils.base import Part


class DBUtils(Part):
    """The object that a notebook sees as `dbutils`."""
