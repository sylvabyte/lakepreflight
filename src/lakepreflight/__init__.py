"""Test Databricks notebooks offline with pytest."""

from importlib.metadata import version

# frames imports PySpark only when its functions run, so this import stays cheap.
from lakepreflight.frames import assert_df_equal

__all__ = ["assert_df_equal"]
__version__ = version("lakepreflight")
