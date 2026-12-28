# Retail sales example

Two Databricks notebooks for a small, invented chain of shops, with pytest tests that run them on your computer. No Databricks workspace is needed.

- `notebooks/ingest_orders.py` reads one day of raw orders from a landing volume, drops rows with no real quantity, and writes the rest to a silver volume.
- `notebooks/daily_store_sales.py` adds up that day's silver orders into revenue per store, with a `%sql` cell, and writes the result to a gold volume.

Both take the day from a `run_date` widget and end with `dbutils.notebook.exit`.

## Run the tests

From the repository root, with [uv](https://docs.astral.sh/uv/) and Java 17:

```bash
uv sync
uv run pytest examples/retail_sales
```

`pytest.ini` makes this folder pytest's root folder, as in a project of your own. Notebook paths such as `notebooks/ingest_orders.py`, and test data paths such as `tests/data`, start from here. It also turns LakePreflight's warnings into test failures.

## What the tests show

- The test maps each volume path the notebooks use to a local folder. Raw data comes from `tests/data`, which is committed and only read. Silver and gold go to the test's own temporary folder, `notebook.tmp_path`.
- `test_ingest_orders.py` runs the first notebook and checks the rows it kept and the value it exited with.
- `test_daily_store_sales.py` runs both notebooks in a row, as a job would, and checks the revenue per store. A second test makes the silver input by hand with `make_df`, to test the second notebook on its own.
- Misuse tests check that an empty `run_date` stops each notebook with its own error, and that a volume path the test did not map raises `PathMappingError`.

The notebooks run as ordinary code on your computer, with the same access as the test.

All data here is invented.
