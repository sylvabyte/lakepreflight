# Databricks notebook source
# MAGIC %md
# MAGIC # LakePreflight contract checks: `dbutils.notebook.exit`
# MAGIC
# MAGIC Checks whether `except` blocks catch `dbutils.notebook.exit`, and which values it accepts.
# MAGIC Each answer's ID matches a line of `tests/contract/README.md`. Import it into a Databricks
# MAGIC workspace and keep its name, `exit_notebook`.
# MAGIC
# MAGIC An exit ends the run, so the widget `case` picks one case per run:
# MAGIC
# MAGIC - `all` (the default): **Run all** runs this same notebook once for each case with
# MAGIC   `dbutils.notebook.run`, then prints the answers as JSON. Each of those runs uses compute.
# MAGIC - Any other case: **Run all** runs just that case, as an ordinary interactive run. If the
# MAGIC   exit is not caught, the notebook stops and shows the exit value; copy that.

# COMMAND ----------

import datetime
import json
import os
import platform
import sys

NOTEBOOK = "./exit_notebook"
CASES = {
    "string_value": "exit with a string, for comparison",
    "except_exception": "exit inside try / except Exception",
    "bare_except": "exit inside try / bare except",
    "except_base_exception": "exit inside try / except BaseException",
    "int_value": "exit with 5",
    "none_value": "exit with None",
    "dict_value": 'exit with {"a": 1}',
    "no_value": "exit with no value",
}

dbutils.widgets.dropdown("case", "all", ["all", *CASES])
case = dbutils.widgets.get("case")


def describe(error):
    """Name a caught exception and the classes it comes from, without its traceback."""
    kind = type(error)
    return {
        "type": f"{kind.__module__}.{kind.__qualname__}",
        "is_exception": isinstance(error, Exception),
        "message": str(error)[:300],
    }


# COMMAND ----------

caught = None
if case == "string_value":
    dbutils.notebook.exit("ok")
elif case == "except_exception":
    try:
        dbutils.notebook.exit("not caught by except Exception")
    except Exception as e:
        caught = describe(e)
elif case == "bare_except":
    try:
        dbutils.notebook.exit("not caught by bare except")
    except:  # noqa: E722 - a bare except is what this case checks
        caught = describe(sys.exc_info()[1])
elif case == "except_base_exception":
    try:
        dbutils.notebook.exit("not caught by except BaseException")
    except BaseException as e:
        caught = describe(e)
elif case == "int_value":
    dbutils.notebook.exit(5)
elif case == "none_value":
    dbutils.notebook.exit(None)
elif case == "dict_value":
    dbutils.notebook.exit({"a": 1})
elif case == "no_value":
    dbutils.notebook.exit()

# COMMAND ----------

# Reached only when the case above did not end the run.
reached_next_cell = True

# COMMAND ----------

# MAGIC %md
# MAGIC ## Print the answers

# COMMAND ----------


def child_result(text):
    """Read a run's exit value: this notebook's JSON if the run got this far, else the value."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return text
    return data if isinstance(data, dict) else text


def run_case(name):
    try:
        return {"exit_value": child_result(dbutils.notebook.run(NOTEBOOK, 300, {"case": name}))}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"[:300]}


if case == "all":
    runs = {name: run_case(name) for name in CASES}
    exit_cases = ("string_value", "except_exception", "bare_except", "except_base_exception")
    value_cases = ("string_value", "int_value", "none_value", "dict_value", "no_value")
    print(
        json.dumps(
            {
                "notebook": "exit_notebook",
                "date": datetime.date.today().isoformat(),
                "environment": {
                    "spark": spark.version,
                    "python": platform.python_version(),
                    "runtime": os.environ.get("DATABRICKS_RUNTIME_VERSION"),
                },
                "cases": CASES,
                "answers": {
                    "exit_caught_by_except": {name: runs[name] for name in exit_cases},
                    "exit_non_string": {name: runs[name] for name in value_cases},
                },
            },
            indent=2,
            ensure_ascii=False,
        )
    )
else:
    # The run got this far, so the exit above was caught: say so, and by what.
    text = json.dumps({"case": case, "reached_next_cell": reached_next_cell, "caught": caught})
    print(text)
    dbutils.notebook.exit(text)
