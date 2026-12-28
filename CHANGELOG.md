# Changelog

Each release of LakePreflight, newest first. Versions follow [PEP 440](https://peps.python.org/pep-0440/): a version such as `0.1.0a1` is a pre-release, published to TestPyPI only.

## 0.1.0 - 2026-12-28

The first release on PyPI: `pip install "lakepreflight[spark]"`. The library is the same as in 0.1.0a1, and the entry below lists what it does.

## 0.1.0a1 - 2026-12-27

The first pre-release, to check the package and the release workflow before 0.1.0.

**Added**

- The `notebook` pytest fixture, registered as a pytest plugin, so it works with no `conftest.py`. `notebook.run(path, widgets=..., secrets=..., paths=...)` runs a Databricks notebook exported as a `.py` source file and returns its exit value, variables, temp views and displayed values.
- Notebook cells: `%md`, `# DBTITLE`, `%python` and `%sql`, with `_sqldf` and `:name` widget values in SQL. `%pip` and `dbutils.library.restartPython()` give a warning. Other magics, mixed cells, SQL scripts and `.ipynb` files raise an error that names the notebook line.
- A fake `dbutils`: widgets, secrets supplied by the test, `dbutils.fs` on mapped local folders, and `dbutils.notebook.exit`. Any other call raises `UnsupportedFeatureError`.
- Path mapping for Spark readers and writers and `dbutils.fs`: `abfss://`, `s3://`, `gs://`, `wasbs://`, `dbfs:/`, `/Volumes/` and `/mnt/` paths go to local files that the test chooses. Unmapped paths, paths written inside SQL text, streaming, and writes inside the project folder raise an error.
- One shared local Spark session per test run, with a separate session for each notebook run.
- A `LakePreflightWarning` for a widget value that the notebook never uses.
- `assert_df_equal` and `make_df` for comparing and building DataFrames in tests.
- Tested on Python 3.11 with PySpark 3.5, and on Python 3.12 with PySpark 4.0 and 4.1. Behavior was compared by hand with Databricks Free Edition.
