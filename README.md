# LakePreflight

Test Databricks notebooks offline with pytest. No cluster, no token.

LakePreflight runs an unmodified Databricks notebook inside an ordinary pytest test, on your laptop or a CI machine. It gives the notebook:

- a local Spark session,
- a fake `dbutils` with widgets, secrets, `dbutils.fs` and `dbutils.notebook.exit`,
- cloud paths such as `abfss://...` or `/Volumes/...` mapped to local files that the test chooses.

Then the test checks what the notebook left behind. LakePreflight catches mistakes before a notebook reaches a workspace. It does not replace testing on real Databricks: permissions, Auto Loader, Photon, Delta tables and cluster behavior still need one.

![A terminal running the quick start below. pytest passes. Then the notebook is changed to sum only price instead of qty times price, and pytest fails, showing each store's wrong total next to the expected one.](https://raw.githubusercontent.com/sylvabyte/lakepreflight/main/docs/images/quickstart.gif)

## Install

```bash
pip install "lakepreflight[spark]"
```

The `spark` extra installs PySpark. Spark needs Java 17. On Windows, work inside WSL2.

Installing LakePreflight gives every pytest run a `notebook` fixture, with no `conftest.py`. Run pytest with `-p no:lakepreflight` to switch it off.

## Quick start

A project with one notebook, its test data and one test. Every file is shown here, and LakePreflight's own tests run this exact project.

`pyproject.toml`:

```toml
[tool.pytest.ini_options]
# LakePreflight's warnings, such as a widget value the notebook never reads, fail the test.
filterwarnings = ["error::lakepreflight.errors.LakePreflightWarning"]
```

`notebooks/daily_sales.py`, a notebook exported from Databricks as a `.py` source file:

```python
# Databricks notebook source
# MAGIC %md
# MAGIC # Daily sales

# COMMAND ----------

dbutils.widgets.text("run_date", "")
run_date = dbutils.widgets.get("run_date")
api_key = dbutils.secrets.get("demo", "api_key")

# COMMAND ----------

from pyspark.sql import functions as F

orders = (
    spark.read.format("csv")
    .option("header", True)
    .option("inferSchema", True)
    .load("abfss://raw@acct.dfs.core.windows.net/orders")
)
orders.createOrReplaceTempView("orders")

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMP VIEW totals AS
# MAGIC SELECT store, SUM(qty * price) AS total FROM orders GROUP BY store

# COMMAND ----------


def shout(s):
    return s.upper()


shout_udf = F.udf(shout)
sales = (
    spark.table("totals")
    .withColumn("store", shout_udf("store"))
    .withColumn("run_date", F.lit(run_date))
)
display(sales)
sales.write.mode("overwrite").parquet("abfss://gold@acct.dfs.core.windows.net/daily_sales")
dbutils.notebook.exit("ok")
```

`tests/data/orders.csv`, invented data:

```csv
store,qty,price
north,2,5.0
north,1,4.5
south,3,2.0
```

`tests/test_daily_sales.py`:

```python
from lakepreflight import assert_df_equal


def test_daily_sales(notebook):
    result = notebook.run(
        "notebooks/daily_sales.py",
        widgets={"run_date": "2026-12-01"},
        secrets={"demo": {"api_key": "x"}},
        paths={
            "abfss://raw@acct.dfs.core.windows.net/orders": "tests/data/orders.csv",
            "abfss://gold@acct.dfs.core.windows.net": notebook.tmp_path / "gold",
        },
    )
    assert result.exit_value == "ok"
    assert_df_equal(
        result["sales"],
        [{"store": "NORTH", "total": 14.5}, {"store": "SOUTH", "total": 6.0}],
        columns=["store", "total"],
    )
```

Run it from the project folder:

```bash
pytest
```

The notebook reads the committed CSV through its cloud path and writes its output to the test's own temporary folder. If the notebook summed only `price`, the test would fail with:

```text
AssertionError: DataFrames differ: 2 rows in actual do not match, and 2 expected rows are missing. ...
  row where store='NORTH': total is 9.5, expected 14.5
  row where store='SOUTH': total is 2.0, expected 6.0
```

A larger example, with two notebooks that run in a row, is in [`examples/retail_sales`](https://github.com/sylvabyte/lakepreflight/tree/main/examples/retail_sales). From a clone of this repository, run it with `uv run pytest examples/retail_sales`.

## Running a notebook

`notebook.run(path, *, widgets=None, secrets=None, paths=None)` runs the notebook's cells in order, in one namespace that has `spark`, `dbutils`, `display` and `displayHTML`. It returns a result:

- `result.exit_value`: the value given to `dbutils.notebook.exit`, as text, or `None`.
- `result["sales"]`: a variable the notebook left behind. A missing name raises an error that lists the variables there are.
- `result.table("totals")`: a temp view the notebook created.
- `result.displays` and `result.html`: what `display` and `displayHTML` were given. They show nothing.

An error in the notebook points at the notebook's own line, also for `%sql` cells.

**Folders.** A relative notebook path, and every relative path in `paths`, starts from pytest's root folder, not from the test file or the folder pytest runs in. pytest takes as root folder the folder of its settings file, such as `pyproject.toml` with a `[tool.pytest.ini_options]` table, or `pytest.ini`. Give your project such settings, as the quick start does: without them, pytest may choose a narrower root folder.

**Each run is separate.** Each run gets its own Spark session, widgets and secrets, so temp views and widget values never leak from one run into the next. One local Spark session is started for the whole test run and shared underneath, because starting Spark takes several seconds.

**Warnings.** A widget value that the test supplies but the notebook never defines or reads gives a `LakePreflightWarning`, because it is usually a typo. The quick start's `filterwarnings` setting turns it into a test failure.

## What a notebook can use

**Cells and magics**

| In the notebook | In LakePreflight |
| --- | --- |
| `# Databricks notebook source` | Required on the first line |
| `%md`, `# DBTITLE` | Skipped |
| `%sql` | Each statement runs through `spark.sql`. `_sqldf` holds the result of the cell's last statement, when it has columns |
| `:name` in `%sql` | Gets the value of the widget `name`, as text |
| `${name}` in `%sql` | Error that suggests `:name` |
| `%python` | Runs as Python |
| `%pip` | Skipped with a warning: install dependencies in the test environment. Code after it in the same cell still runs |
| `dbutils.library.restartPython()` | A warning, and the notebook's variables are cleared, as after a restart |
| `%run`, `%sh`, `%fs`, `%scala`, `%r` and other magics | Error that names the line |
| A cell that mixes a magic with other code | Error that asks for separate cells |
| SQL scripts (`BEGIN ... END`) | Error |
| `.ipynb` notebooks | Error that says to export the notebook as a `.py` source file |

**`dbutils`**

| Call | In LakePreflight |
| --- | --- |
| `widgets.text`, `dropdown`, `combobox`, `multiselect` | Define a widget with its default. A value from the test wins, and may be outside a `dropdown`'s or `multiselect`'s choices, as a job parameter may |
| `widgets.get`, `getAll` | Return text. Reading a widget that does not exist is an error |
| `widgets.remove`, `removeAll` | Supported |
| `secrets.get`, `list`, `listScopes` | Only the scopes and keys that the test supplies. A missing one is an error that says what exists. Values are never shown |
| `fs.ls`, `cp`, `mv`, `rm`, `mkdirs`, `put`, `head` | Work on the local folders that the test maps |
| `fs.mount`, `unmount` | Error that suggests a path mapping |
| `notebook.exit` | Stops the run. Its value, turned into text, is `result.exit_value` |
| Anything else | `UnsupportedFeatureError` |

## Paths

`paths` maps the paths that a notebook uses to local files and folders. The keys may be `abfss://`, `s3://`, `gs://` or `wasbs://` addresses, `dbfs:/` paths, `/Volumes/...` or `/mnt/...`. `/Volumes/...` and `dbfs:/Volumes/...` are the same path.

- The longest matching key wins, and keys match whole path parts only: `.../orders` does not match `.../orders_old`.
- Spark's readers and writers, `dbutils.fs` and the notebook's paths all follow the same mapping.
- A cloud path with no mapping is an error that names the path and says to add it to `paths`. So is an unmapped path without a scheme, such as `/tmp/orders.csv`, which on Databricks means DBFS.
- Writes may only land inside a mapped folder, and never inside your project folder, even through a symbolic link. This keeps committed test data from changing. Map outputs to `notebook.tmp_path`.
- Keep pytest's `--basetemp` outside your project. `notebook.tmp_path` is inside it, so with `--basetemp` inside the project, every write to `notebook.tmp_path` is refused.
- A path written inside SQL text, such as ``SELECT * FROM csv.`abfss://...` ``, is an error that says to read the file in Python instead.
- Streaming (`readStream`, `writeStream`) is an error.
- A relative path in Python's `open()` reads from the notebook's own folder. Other paths in `open()` are not mapped.

## Comparing DataFrames

```python
from lakepreflight import assert_df_equal, make_df
```

`assert_df_equal(actual, expected, *, columns=None, ignore_order=True, tolerance=0.0)` fails with a short difference unless the DataFrame `actual` holds the `expected` rows.

- `expected` is a DataFrame, or a list of dictionaries or Rows.
- Without `columns`, both sides must have the same columns. With `columns`, only those are compared.
- Row order is ignored unless `ignore_order=False`. Duplicate rows count, a null matches only a null, and NaN matches NaN.
- Values must have the same type: `14` does not match `14.0`, and `True` does not match `1`. An expected DataFrame must also have the same column types.
- `tolerance` allows that much difference between floating-point values, but not inside arrays, maps or structs.
- A failure names what differs in the closest row, such as `row where store='NORTH': total is 9.5, expected 14.5`, and shows at most 10 rows.

`make_df(rows, schema=None)` builds a small DataFrame from dictionaries or Rows. `schema` is DDL text, such as `"store string, total double"`, or a `StructType`. Without one, the columns follow the first row and Spark infers their types. During a run, the DataFrame belongs to the run's session.

## Limitations

- **Notebooks run as ordinary code on your computer,** with the same access as the test that runs them. LakePreflight is not a sandbox: it redirects paths and fakes `dbutils`, but it cannot stop code from doing anything else. Run only notebooks you would run yourself.
- **Not supported in this version:** `%run`, `dbutils.notebook.run`, `.ipynb` notebooks, Delta tables, streaming and SQL scripts. Each one that LakePreflight detects raises an error instead of being skipped.
- **Tables are shared.** Temp views stay inside a run, but tables made with `CREATE TABLE` or `saveAsTable`, and global temp views, are seen by every later run in the same pytest session. Prefer temp views, or drop the tables you create.
- **Timestamps** that a test collects from Spark follow the time zone of the computer running the tests, while the Spark session uses UTC. A test that compares timestamps can pass on one computer and fail on another, so LakePreflight does not support comparing timestamps yet. Dates are not affected.
- **ANSI SQL mode** follows Spark's default, which differs by version: off with PySpark 3.5, on with 4.0 and 4.1. It changes how invalid casts, overflow and division by zero behave, so a notebook can give different results with different PySpark versions.
- **Checked against Databricks by hand, in part.** LakePreflight's fakes were compared with Databricks Free Edition. Where the two differ on purpose, usually because Databricks silently drops code or a value and LakePreflight raises an error instead, the reasons are listed in [Differences kept on purpose](https://github.com/sylvabyte/lakepreflight/blob/main/tests/contract/README.md#differences-kept-on-purpose).

## Supported versions

Spark tests run in CI on Ubuntu with Java 17, for each of these:

| Python | PySpark |
| --- | --- |
| 3.11 | 3.5 |
| 3.12 | 4.0 |
| 3.12 | 4.1 |

The tests that need no Spark also run on Windows and macOS. Spark itself is tested only on Ubuntu; on Windows, use WSL2.

The comparison with real Databricks was run by hand on Databricks Free Edition only: serverless compute with Spark 4.2.0, environment version 6.10. PySpark 4.2 is not supported locally yet. Secrets were not compared, and no other runtime was checked.

## Similar projects

These projects also help with testing Databricks code. The descriptions come from their own pages.

- [databricks-test](https://pypi.org/project/databricks-test/) runs notebooks locally under pytest with a mocked `dbutils`. Each notebook needs a setup cell at the top. Its last release was in March 2020.
- [dbx-test](https://pypi.org/project/dbx-test/) runs tests remotely on Databricks, on serverless compute or a cluster, with support for bundles.
- [databricks-notebooks](https://github.com/MarthinusBosman/databricks-notebooks) is a VS Code extension that opens Databricks `.py` notebooks as notebooks and runs their cells on a local kernel.
- [databricks-emulator](https://github.com/calvinchengx/databricks-emulator) is a local server that emulates a Databricks workspace, with jobs, DBFS and Unity Catalog, for Databricks' own SDK, CLI and Terraform provider.

LakePreflight is different in that it runs an unmodified notebook inside a pytest test, with no network and no workspace.

## About

An independent open-source project by [Sylvabyte Labs](https://github.com/sylvabyte). Not affiliated with or endorsed by Databricks.

Maintainers: Rajas Sanjay Ubhare ([@rajasubhare](https://github.com/rajasubhare)) and Mayankkumar Patel ([@mayankpatelcs](https://github.com/mayankpatelcs)).

What changed in each release is in the [changelog](https://github.com/sylvabyte/lakepreflight/blob/main/CHANGELOG.md).

To report a bug or help, see [Contributing](https://github.com/sylvabyte/lakepreflight/blob/main/CONTRIBUTING.md). To report a security problem privately, see the [security policy](https://github.com/sylvabyte/lakepreflight/blob/main/SECURITY.md).

Everyone taking part is expected to follow the [Code of Conduct](https://github.com/sylvabyte/lakepreflight/blob/main/CODE_OF_CONDUCT.md).

Licensed under the [Apache License 2.0](https://github.com/sylvabyte/lakepreflight/blob/main/LICENSE).
