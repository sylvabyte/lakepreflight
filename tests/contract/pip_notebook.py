# Databricks notebook source
# MAGIC %md
# MAGIC # LakePreflight contract checks: `%pip` and `restartPython()`
# MAGIC
# MAGIC Checks whether code in the same cell as `%pip install` runs, and whether code after
# MAGIC `dbutils.library.restartPython()` in the same cell runs, and what a restart forgets,
# MAGIC also when `restartPython()` is inside a `%pip` cell. Import it into a Databricks
# MAGIC workspace, click **Run all** and copy the JSON that the last cell prints. Each answer's ID
# MAGIC matches a line of `tests/contract/README.md`.
# MAGIC
# MAGIC Restarting Python forgets every variable, so each cell writes what it saw to a small file
# MAGIC in the volume `workspace.lakepreflight_checks.scratch`, and the last cell reads them all.
# MAGIC The `%pip` cell installs the small public package `six`. If it fails, **Run all** stops:
# MAGIC copy its error message, then run each remaining cell yourself, one at a time.

# COMMAND ----------

RUN = "/Volumes/workspace/lakepreflight_checks/scratch/pip"

spark.sql("CREATE SCHEMA IF NOT EXISTS workspace.lakepreflight_checks")
spark.sql("CREATE VOLUME IF NOT EXISTS workspace.lakepreflight_checks.scratch")
try:
    dbutils.fs.rm(RUN, recurse=True)
except Exception:
    pass  # nothing left from an earlier run
dbutils.fs.mkdirs(RUN)

before_pip = "set"

# COMMAND ----------

# MAGIC %pip install --quiet six
# MAGIC dbutils.fs.put("/Volumes/workspace/lakepreflight_checks/scratch/pip/after_pip", "ran")

# COMMAND ----------

RUN = "/Volumes/workspace/lakepreflight_checks/scratch/pip"
dbutils.fs.put(f"{RUN}/variables_kept_after_pip", str("before_pip" in globals()))

before_restart = "set"

# COMMAND ----------

dbutils.library.restartPython()
dbutils.fs.put("/Volumes/workspace/lakepreflight_checks/scratch/pip/after_restart", "ran")
set_after_restart = "set"

# COMMAND ----------

RUN = "/Volumes/workspace/lakepreflight_checks/scratch/pip"
dbutils.fs.put(f"{RUN}/variables_kept_after_restart", str("before_restart" in globals()))
dbutils.fs.put(f"{RUN}/variable_set_after_restart_kept", str("set_after_restart" in globals()))

before_pip_restart = "set"

# COMMAND ----------

# MAGIC %pip install --quiet six
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

RUN = "/Volumes/workspace/lakepreflight_checks/scratch/pip"
dbutils.fs.put(
    f"{RUN}/variables_kept_after_restart_in_pip_cell", str("before_pip_restart" in globals())
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean up and print the answers

# COMMAND ----------

import datetime
import json
import os
import platform

RUN = "/Volumes/workspace/lakepreflight_checks/scratch/pip"


def marker(name):
    """Return what a cell wrote, or None if that cell never got that far."""
    try:
        text = dbutils.fs.head(f"{RUN}/{name}")
    except Exception:
        return None
    return {"True": True, "False": False}.get(text, text)


answers = {
    "pip_code_after_install": {
        "code_in_pip_cell_ran": marker("after_pip"),
        "variables_kept_after_pip": marker("variables_kept_after_pip"),
    },
    "pip_code_after_restart": {
        "code_after_restart_ran": marker("after_restart"),
        "variables_kept_after_restart": marker("variables_kept_after_restart"),
    },
    "pip_variables_set_after_restart": {
        "variable_set_after_restart_kept": marker("variable_set_after_restart_kept"),
        "variables_kept_after_restart_in_pip_cell": marker(
            "variables_kept_after_restart_in_pip_cell"
        ),
    },
}
dbutils.fs.rm(RUN, recurse=True)

print(
    json.dumps(
        {
            "notebook": "pip_notebook",
            "date": datetime.date.today().isoformat(),
            "environment": {
                "spark": spark.version,
                "python": platform.python_version(),
                "runtime": os.environ.get("DATABRICKS_RUNTIME_VERSION"),
            },
            "answers": answers,
        },
        indent=2,
        ensure_ascii=False,
    )
)
