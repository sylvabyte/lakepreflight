# Databricks notebook source
# MAGIC %md
# MAGIC # LakePreflight contract checks: SQL cells
# MAGIC
# MAGIC Checks what `%sql` cells leave in `_sqldf`, and how widget values get into SQL. Import it
# MAGIC into a Databricks workspace, click **Run all** and copy the JSON that the last cell prints.
# MAGIC Each answer's ID matches a line of `tests/contract/README.md`.
# MAGIC
# MAGIC It defines two widgets, `lp_run_date` and `lp_count`, and removes them at the end. It
# MAGIC creates temp views and one small table, `workspace.lakepreflight_checks.lp_sqldf_insert`,
# MAGIC and drops them all at the end.

# COMMAND ----------

import datetime
import json
import os
import platform

answers = {}


def plain(value):
    """Turn a value into something JSON can show, keeping str, int, float, bool and None."""
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    return repr(value)


def outcome(fn):
    """Run fn and describe what happened: the value it returned, or the error it raised."""
    try:
        return {"value": plain(fn())}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"[:300]}


def check(question, **cases):
    """Add cases to the answer for one README question. A question here spans several cells."""
    answers.setdefault(question, {}).update({name: outcome(fn) for name, fn in cases.items()})


def sqldf():
    """Describe what `_sqldf` holds now: its columns and first rows, or that it is not set."""
    df = globals().get("_sqldf")
    if df is None:
        return "not set"
    return {"columns": df.columns, "rows": [r.asDict() for r in df.limit(3).collect()]}


def sqldf_columns():
    """Like sqldf, but without rows, which could name other tables in the workspace."""
    df = globals().get("_sqldf")
    return "not set" if df is None else {"columns": df.columns}


environment = {
    "spark": spark.version,
    "python": platform.python_version(),
    "runtime": os.environ.get("DATABRICKS_RUNTIME_VERSION"),
    "session_class": f"{type(spark).__module__}.{type(spark).__qualname__}",
}

check("sql_sqldf", before_any_sql=sqldf)

# Databricks does not allow creating a widget in the same cell that removed one.
dbutils.widgets.removeAll()

# COMMAND ----------

dbutils.widgets.text("lp_run_date", "2026-12-01")
dbutils.widgets.text("lp_count", "5")

# COMMAND ----------

# MAGIC %md
# MAGIC ## `_sqldf`
# MAGIC
# MAGIC Each `%sql` cell below is followed by a Python cell that records what `_sqldf` holds.
# MAGIC If `_sqldf` changes only after queries, it still holds the earlier query after a
# MAGIC `CREATE VIEW`.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT 'query' AS marker

# COMMAND ----------

check("sql_sqldf", after_query=sqldf)

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMP VIEW lp_sql_view AS SELECT 1 AS x

# COMMAND ----------

check("sql_sqldf", after_create_view=sqldf)

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT 'first' AS marker;
# MAGIC SELECT 'second' AS marker

# COMMAND ----------

check("sql_sqldf", after_two_queries_in_one_cell=sqldf)

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT 'query before view' AS marker;
# MAGIC CREATE OR REPLACE TEMP VIEW lp_sql_view_2 AS SELECT 2 AS x

# COMMAND ----------

check("sql_sqldf", after_query_then_view_in_one_cell=sqldf)

# COMMAND ----------

# MAGIC %md
# MAGIC ## `_sqldf` after other statements
# MAGIC
# MAGIC Before each `%sql` cell below, a Python cell clears `_sqldf`, so "not set" afterwards
# MAGIC means that statement did not set it. Only column names are recorded for `SHOW TABLES`
# MAGIC and `DESCRIBE`. The table `lp_sqldf_insert` is created for `INSERT INTO` and dropped at
# MAGIC the end.

# COMMAND ----------

spark.sql("CREATE SCHEMA IF NOT EXISTS workspace.lakepreflight_checks")
spark.sql("CREATE OR REPLACE TABLE workspace.lakepreflight_checks.lp_sqldf_insert (x INT)")
globals().pop("_sqldf", None)

# COMMAND ----------

# MAGIC %sql
# MAGIC SHOW TABLES IN workspace.lakepreflight_checks

# COMMAND ----------

check("sql_sqldf_other_statements", show_tables=sqldf_columns)
globals().pop("_sqldf", None)

# COMMAND ----------

# MAGIC %sql
# MAGIC DESCRIBE lp_sql_view

# COMMAND ----------

check("sql_sqldf_other_statements", describe=sqldf_columns)
globals().pop("_sqldf", None)

# COMMAND ----------

# MAGIC %sql
# MAGIC INSERT INTO workspace.lakepreflight_checks.lp_sqldf_insert VALUES (1), (2)

# COMMAND ----------

check("sql_sqldf_other_statements", insert_into=sqldf)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Widget values in SQL
# MAGIC
# MAGIC `typeof` shows whether a value arrives as a string. `lp_count` holds `5`, which looks
# MAGIC like a number.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT
# MAGIC   :lp_run_date AS run_date,
# MAGIC   typeof(:lp_run_date) AS run_date_type,
# MAGIC   :lp_count AS count,
# MAGIC   typeof(:lp_count) AS count_type

# COMMAND ----------

check("sql_named_param", named=sqldf)

# If the next SQL cell fails, the cell after it then records "not set" instead of this result.
globals().pop("_sqldf", None)

# COMMAND ----------

# MAGIC %md
# MAGIC ## `${name}` in SQL
# MAGIC
# MAGIC These two cells may fail, which stops **Run all**. If one fails, copy its error message
# MAGIC to paste along with the JSON, then run each remaining cell yourself, one at a time.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT '${lp_run_date}' AS run_date

# COMMAND ----------

check("sql_dollar_param", inside_quotes=sqldf)
globals().pop("_sqldf", None)

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT ${lp_count} AS count

# COMMAND ----------

check("sql_dollar_param", without_quotes=sqldf)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean up and print the answers

# COMMAND ----------

spark.catalog.dropTempView("lp_sql_view")
spark.catalog.dropTempView("lp_sql_view_2")
spark.sql("DROP TABLE IF EXISTS workspace.lakepreflight_checks.lp_sqldf_insert")
dbutils.widgets.removeAll()

print(
    json.dumps(
        {
            "notebook": "sql_notebook",
            "date": datetime.date.today().isoformat(),
            "environment": environment,
            "answers": answers,
        },
        indent=2,
        ensure_ascii=False,
    )
)
