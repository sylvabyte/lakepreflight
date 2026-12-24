# Databricks notebook source
# MAGIC %md
# MAGIC # LakePreflight contract checks: cells
# MAGIC
# MAGIC Checks how Databricks splits a source file into cells. Import it into a Databricks
# MAGIC workspace, then, **before running it**, export it again with **File > Export > Source
# MAGIC file** and keep that file: it shows exactly how Databricks split the cells. Then click
# MAGIC **Run all** and copy the JSON that the last cell prints. Each answer's ID matches a line
# MAGIC of `tests/contract/README.md`.

# COMMAND ----------

import datetime
import json
import os
import platform

answers = {}
environment = {
    "spark": spark.version,
    "python": platform.python_version(),
    "runtime": os.environ.get("DATABRICKS_RUNTIME_VERSION"),
}

# COMMAND ----------

# MAGIC %md
# MAGIC A markdown cell that also has a Python line.
mixed_markdown_first = "ran"

# COMMAND ----------

mixed_python_first = "ran"
# MAGIC %md
# MAGIC A Python line, then markdown in the same cell.

# COMMAND ----------

answers["cells_magic_mixed_with_python"] = {
    "markdown_first_python_line_ran": "mixed_markdown_first" in globals(),
    "python_first_python_line_ran": "mixed_python_first" in globals(),
}

# COMMAND ----------

# MAGIC %md
# MAGIC The next cell has a cell separator line inside a string. If Databricks splits it into
# MAGIC two cells, they fail with a `SyntaxError` and **Run all** stops. Then copy the error
# MAGIC message, and run each remaining cell yourself, one at a time.

# COMMAND ----------

text_with_separator = """first line
# COMMAND ----------
last line"""

# COMMAND ----------

answers["cells_command_in_string"] = {
    "string_kept_in_one_cell": "text_with_separator" in globals(),
    "string": globals().get("text_with_separator"),
}

# COMMAND ----------

# MAGIC %md
# MAGIC ## Print the answers

# COMMAND ----------

print(
    json.dumps(
        {
            "notebook": "cells_notebook",
            "date": datetime.date.today().isoformat(),
            "environment": environment,
            "answers": answers,
        },
        indent=2,
        ensure_ascii=False,
    )
)
