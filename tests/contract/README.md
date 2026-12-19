# Contract tests

These will compare the fake `dbutils` with the real one. Nothing is here yet.

They are run by hand in a Databricks workspace, never in CI, and `uv run pytest` does not collect this folder.

Before saving any output here, remove workspace names, user names, email addresses and tokens.

## To check on real Databricks

- Does a `# COMMAND ----------` line inside a multi-line string start a new cell? LakePreflight assumes it does.
- What happens when one cell mixes a magic such as `%md` with ordinary Python code? LakePreflight raises an error.
- Does ordinary code in the same cell as `%pip` run after the install? LakePreflight raises an error.
