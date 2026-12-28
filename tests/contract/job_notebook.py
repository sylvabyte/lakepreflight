# Databricks notebook source
# MAGIC %md
# MAGIC # LakePreflight contract checks: job parameters and typed widget values
# MAGIC
# MAGIC Checks how widgets treat values that come from outside the notebook. Each answer's ID
# MAGIC matches a line of `tests/contract/README.md`. It works in two ways:
# MAGIC
# MAGIC - **As a job.** Run it as a notebook task with these task parameters, then copy the JSON
# MAGIC   from the run's output:
# MAGIC
# MAGIC   | Key | Value |
# MAGIC   | --- | --- |
# MAGIC   | `lp_mode` | `job` |
# MAGIC   | `lp_undefined` | `from job` |
# MAGIC   | `lp_redefined` | `from job` |
# MAGIC   | `lp_removed` | `from job` |
# MAGIC   | `lp_choice` | `c` |
# MAGIC   | `lp_multi` | `c` |
# MAGIC   | `lp_choice_empty` | (leave empty) |
# MAGIC   | `lp_choice_two` | `a,b` |
# MAGIC   | `lp_multi_empty` | (leave empty) |
# MAGIC
# MAGIC   If the job page refuses a parameter with an empty value, leave that one out and say so
# MAGIC   with the JSON.
# MAGIC
# MAGIC - **Interactively.** Click **Run all**. Type `typed` into the widget `lp_typed` at the
# MAGIC   top, then click **Run all** again, and copy the JSON from that second run.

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


def define_and_get(kind, name, default, choices=None):
    def run():
        make = getattr(dbutils.widgets, kind)
        if choices is None:
            make(name, default)
        else:
            make(name, default, choices)
        return dbutils.widgets.get(name)

    return run


environment = {
    "spark": spark.version,
    "python": platform.python_version(),
    "runtime": os.environ.get("DATABRICKS_RUNTIME_VERSION"),
}

# A job sets lp_mode to "job". Run by hand, the widget keeps its default.
dbutils.widgets.text("lp_mode", "interactive")
mode = dbutils.widgets.get("lp_mode")

# COMMAND ----------

# MAGIC %md
# MAGIC ## As a job

# COMMAND ----------

if mode == "job":
    check(
        "widgets_job_param_undefined",
        get_without_defining=lambda: dbutils.widgets.get("lp_undefined"),
    )
    check(
        "widgets_value_survives_redefine",
        job_param_after_first_default=define_and_get("text", "lp_redefined", "first"),
        job_param_after_second_default=define_and_get("text", "lp_redefined", "second"),
    )
    check(
        "widgets_outside_choices",
        job_param_dropdown_outside=define_and_get("dropdown", "lp_choice", "a", ["a", "b"]),
        job_param_multiselect_outside=define_and_get("multiselect", "lp_multi", "a", ["a", "b"]),
    )
    check(
        "widgets_parameter_any_text",
        dropdown_empty=define_and_get("dropdown", "lp_choice_empty", "a", ["a", "b"]),
        dropdown_two_choices=define_and_get("dropdown", "lp_choice_two", "a", ["a", "b"]),
        multiselect_empty=define_and_get("multiselect", "lp_multi_empty", "a", ["a", "b"]),
    )
    check(
        "widgets_job_param_after_remove",
        before_remove=define_and_get("text", "lp_removed", "default"),
        remove=lambda: dbutils.widgets.remove("lp_removed"),
    )

# COMMAND ----------

# Databricks does not allow creating a widget in the same cell that removed one.
if mode == "job":
    check(
        "widgets_job_param_after_remove",
        defined_again=define_and_get("text", "lp_removed", "default again"),
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Interactively
# MAGIC
# MAGIC On the first run these show the defaults. On the second run, after you typed `typed`,
# MAGIC they show whether the typed value survives defining the widget again.

# COMMAND ----------

if mode != "job":
    check(
        "widgets_value_survives_redefine",
        typed_after_first_default=define_and_get("text", "lp_typed", "first"),
        typed_after_second_default=define_and_get("text", "lp_typed", "second"),
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Print the answers

# COMMAND ----------

text = json.dumps(
    {
        "notebook": "job_notebook",
        "mode": mode,
        "date": datetime.date.today().isoformat(),
        "environment": environment,
        "answers": answers,
    },
    indent=2,
    ensure_ascii=False,
)
print(text)
if mode == "job":
    # Also shows the answers on the job run's page.
    dbutils.notebook.exit(text)
