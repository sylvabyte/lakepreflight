# Contract tests

These will compare the fake `dbutils` with the real one. Nothing is here yet.

They are run by hand in a Databricks workspace, never in CI, and `uv run pytest` does not collect this folder.

Before saving any output here, remove workspace names, user names, email addresses and tokens.

## To check on real Databricks

- Does a `# COMMAND ----------` line inside a multi-line string start a new cell? LakePreflight assumes it does.
- What happens when one cell mixes a magic such as `%md` with ordinary Python code? LakePreflight raises an error.
- Does ordinary code in the same cell as `%pip` run after the install? LakePreflight raises an error.
- Does `dbutils.widgets.get` return a job parameter that the notebook never defined as a widget? LakePreflight returns it.
- After `dbutils.widgets.remove`, does a job parameter come back when the widget is defined again? LakePreflight brings it back.
- Defining a `text` widget again with another default uses the new default (seen once, by hand). Do `dropdown`, `combobox` and `multiselect` do the same? LakePreflight assumes they do.
- Does a job parameter, or a value typed into the widget, survive defining the widget again with another default? LakePreflight keeps the value from the test.
- Does removing a widget that does not exist fail? LakePreflight raises an error.
- Can a `dropdown` or `multiselect` have a default or a job parameter outside its choices, and can a `multiselect` be empty? LakePreflight raises an error.
- Can a `combobox` have a default outside its choices? LakePreflight allows it.
- Do widget defaults and choices that are not strings fail? LakePreflight raises an error.
- Are secret scope names and keys case-sensitive? LakePreflight treats them as case-sensitive.
- Do `dbutils.secrets.list` and `listScopes` return objects with `key` and `name`? LakePreflight returns such objects.
- Does `except Exception` or a bare `except:` around `dbutils.notebook.exit` catch the exit? In LakePreflight only the bare `except:` does.
- Does `dbutils.notebook.exit` accept a value that is not a string, or no value? LakePreflight raises an error.
- Does code after `dbutils.library.restartPython()` in the same cell still run? LakePreflight runs it.
- Does a path without a scheme, such as `/tmp/orders.csv`, mean DBFS in `spark.read` and `dbutils.fs`, or the driver's local disk? LakePreflight reads it from the local disk, and refuses to write to it unless it is mapped.
- Does `dbutils.fs.ls` end folder names and paths in `/`, give folders a size of 0, give `modificationTime` in milliseconds, and return just the file when given a file? LakePreflight does all four.
- Do `dbutils.fs.cp`, `mv`, `rm`, `mkdirs` and `put` return `True`? LakePreflight returns `True`.
- Do `dbutils.fs.cp`, `mv` and `rm` refuse a folder without `recurse=True`, even an empty one? LakePreflight raises an error.
- Does `dbutils.fs.rm` of a missing path fail, or return `False`? LakePreflight raises an error.
- Does `dbutils.fs.cp` or `mv` of a file onto an existing folder put the file inside that folder? LakePreflight raises an error. Copying over an existing file replaces it.
- Does `dbutils.fs.cp` with `recurse=True` onto an existing folder merge the two? LakePreflight merges them.
- Does `dbutils.fs.put` create missing parent folders? LakePreflight creates them.
- Does `dbutils.fs.head` read 65,536 bytes by default, and what does it do with a character cut in half at the end? LakePreflight shows a replacement mark.
- Does the error for a missing path contain `java.io.FileNotFoundException`? LakePreflight's message does.
- Is `spark.sql.session.timeZone` UTC by default on Databricks, for serverless compute and for clusters? LakePreflight uses UTC.
- Is `_sqldf` set by every `%sql` statement, including ones that return no rows such as `CREATE VIEW`, or only by queries? LakePreflight sets it after every statement, so it holds the result of the last one.
- In a `%sql` cell, does `:name` get the value of the widget `name`, on which runtime versions, and always as a string? LakePreflight fills it in as a string.
- Does `'${name}'` in a `%sql` cell still get the widget's value, also inside quotes? LakePreflight raises an error that suggests `:name`.
- In a notebook, do `SparkSession.builder.getOrCreate()` and `SparkSession.getActiveSession()` return the notebook's own `spark`, so that temp views made through them are the notebook's own? LakePreflight returns the run's own session.
