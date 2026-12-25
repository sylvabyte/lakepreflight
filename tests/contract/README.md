# Contract tests

These compare the fake `dbutils` with the real one.

They are run by hand in a Databricks workspace, never in CI, and `uv run pytest` does not collect this folder.

Before saving any output here, remove workspace names, user names, email addresses and tokens.

## Notebooks

- `contract_notebook.py`: import it into a Databricks workspace, click **Run all** and copy the JSON that the last cell prints. It creates the schema `workspace.lakepreflight_checks` with the volume `scratch` if they are missing, and removes the files it wrote at the end. The secrets questions need a secret scope `lakepreflight_checks` with a key `demo_key` that holds an invented value.
- `sql_notebook.py`: run it the same way. It defines the widgets `lp_run_date` and `lp_count` and creates temp views only. Its last two `%sql` cells may fail and stop **Run all**; the notebook says what to do then.
- `cells_notebook.py`: run it the same way. Two of its cells fail with a `SyntaxError`, which is part of the answer; after each, run the remaining cells one at a time. Exporting the imported notebook does not show how Databricks split the cells, because the export gives back the same text.
- `pip_notebook.py`: run it the same way. It installs the public package `six`, restarts Python, and keeps what it saw in small files in the volume `scratch`, which it removes at the end.
- `exit_notebook.py`: keep its name `exit_notebook` when importing it. With its widget `case` left at `all`, **Run all** runs the notebook once for each case through `dbutils.notebook.run` and prints the JSON. Choosing one case in the widget runs only that case, as an ordinary interactive run.
- `job_notebook.py`: run it twice. First as a job, with a notebook task that has the task parameters listed at the top of the notebook, then copy the JSON from the run's output. Then by hand: click **Run all**, type `typed` into the widget `lp_typed`, click **Run all** again and copy the JSON from that second run.

Each answer in the JSON has the ID of its question in the list below. The cleaned answers are saved in `results/`, one file per notebook. What could only be seen on screen, such as an error that stopped the run, is added by hand under `seen_on_screen`.

## To check on real Databricks

Answers marked **Checked** come from Databricks Free Edition: serverless compute, Spark 4.2.0 through Spark Connect, Python 3.12.3 (environment `client.6.10`). Files were checked in a Unity Catalog volume, because Free Edition turns off the DBFS root. The JSON for each answer is in `results/`.

- `cells_command_in_string`: Does a `# COMMAND ----------` line inside a multi-line string start a new cell? LakePreflight assumes it does. **Checked 2026-12-25:** it does. The string is cut into two cells, and the first fails with a `SyntaxError`.
- `cells_magic_mixed_with_python`: What happens when one cell mixes a magic such as `%md` with ordinary Python code? LakePreflight raises an error. **Checked 2026-12-25:** when the magic comes first, the whole cell is markdown, and the Python line is shown as text and never runs, with no error. When Python comes first, the cell stays Python with the `# MAGIC ` prefixes removed, and fails with a `SyntaxError`.
- `pip_code_after_install`: Does ordinary code in the same cell as `%pip` run after the install? LakePreflight raises an error.
- `widgets_job_param_undefined`: Does `dbutils.widgets.get` return a job parameter that the notebook never defined as a widget? LakePreflight returns it.
- `widgets_job_param_after_remove`: After `dbutils.widgets.remove`, does a job parameter come back when the widget is defined again? LakePreflight brings it back.
- `widgets_redefine_default`: Defining a `text` widget again with another default uses the new default (seen once, by hand). Do `dropdown`, `combobox` and `multiselect` do the same? LakePreflight assumes they do. **Checked 2026-12-25:** all four kinds use the new default.
- `widgets_value_survives_redefine`: Does a job parameter, or a value typed into the widget, survive defining the widget again with another default? LakePreflight keeps the value from the test.
- `widgets_remove_missing`: Does removing a widget that does not exist fail? LakePreflight raises an error. **Checked 2026-12-25:** it fails with `InputWidgetNotDefined`.
- `widgets_outside_choices`: Can a `dropdown` or `multiselect` have a default or a job parameter outside its choices, and can a `multiselect` be empty? LakePreflight raises an error. **Checked 2026-12-25:** a `dropdown` or `multiselect` default outside its choices fails with `DefaultValueNotInChoicesList`, and so does an empty `multiselect` default. A job parameter outside the choices is not checked yet.
- `widgets_combobox_outside_choices`: Can a `combobox` have a default outside its choices? LakePreflight allows it. **Checked 2026-12-25:** it can.
- `widgets_non_string`: Do widget defaults and choices that are not strings fail? LakePreflight raises an error. **Checked 2026-12-25:** they fail with a `TypeError`, for defaults and for choices.
- `secrets_case`: Are secret scope names and keys case-sensitive? LakePreflight treats them as case-sensitive. **Not checked:** the 2026-12-25 run had no secret scope. It only showed that a missing scope gives `IllegalArgumentException: Secret does not exist with scope: ... and key: ...`.
- `secrets_list_shape`: Do `dbutils.secrets.list` and `listScopes` return objects with `key` and `name`? LakePreflight returns such objects. **Not checked:** the 2026-12-25 run had no secret scope, so `list` failed and `listScopes` returned an empty list.
- `exit_caught_by_except`: Does `except Exception` or a bare `except:` around `dbutils.notebook.exit` catch the exit? In LakePreflight only the bare `except:` does.
- `exit_non_string`: Does `dbutils.notebook.exit` accept a value that is not a string, or no value? LakePreflight raises an error.
- `pip_code_after_restart`: Does code after `dbutils.library.restartPython()` in the same cell still run? LakePreflight runs it.
- `paths_no_scheme`: Does a path without a scheme, such as `/tmp/orders.csv`, mean DBFS in `spark.read` and `dbutils.fs`, or the driver's local disk? LakePreflight reads it from the local disk, and refuses to write to it unless it is mapped. **Checked 2026-12-25:** `dbutils.fs` and `spark.read` take it as a path in the DBFS root, which Free Edition turns off (`DBFS_DISABLED`). Python's `open()` uses the local disk, and `dbutils.fs` refuses a `file:` path outside `/Workspace`.
- `fs_ls_shape`: Does `dbutils.fs.ls` end folder names and paths in `/`, give folders a size of 0, give `modificationTime` in milliseconds, and return just the file when given a file? LakePreflight does all four. **Checked 2026-12-25:** it does all four. It also gives paths with `dbfs:` in front: listing `/Volumes/...` returns `dbfs:/Volumes/...`.
- `fs_return_values`: Do `dbutils.fs.cp`, `mv`, `rm`, `mkdirs` and `put` return `True`? LakePreflight returns `True`. **Checked 2026-12-25:** they all return `True`.
- `fs_folder_without_recurse`: Do `dbutils.fs.cp`, `mv` and `rm` refuse a folder without `recurse=True`, even an empty one? LakePreflight raises an error. **Checked 2026-12-25:** `cp` and `mv` refuse full and empty folders. `rm` refuses a full folder, but removes an empty one and returns `True`.
- `fs_rm_missing`: Does `dbutils.fs.rm` of a missing path fail, or return `False`? LakePreflight raises an error. **Checked 2026-12-25:** it returns `False`, with or without `recurse=True`.
- `fs_file_onto_existing`: Does `dbutils.fs.cp` or `mv` of a file onto an existing folder put the file inside that folder? LakePreflight raises an error. Copying over an existing file replaces it. **Checked 2026-12-25:** the file goes inside the folder. Copying or moving over an existing file replaces it.
- `fs_cp_recurse_merge`: Does `dbutils.fs.cp` with `recurse=True` onto an existing folder merge the two? LakePreflight merges them. **Checked 2026-12-25:** it merges them, and files with the same name are replaced.
- `fs_put_parents`: Does `dbutils.fs.put` create missing parent folders? LakePreflight creates them. **Checked 2026-12-25:** it does.
- `fs_head`: Does `dbutils.fs.head` read 65,536 bytes by default, and what does it do with a character cut in half at the end? LakePreflight shows a replacement mark. **Checked 2026-12-25:** it reads 65,536 bytes, and a character cut in half becomes a replacement mark.
- `fs_missing_error_text`: Does the error for a missing path contain `java.io.FileNotFoundException`? LakePreflight's message does. **Checked 2026-12-25:** not in a volume: `dbutils.fs` raises `com.databricks.sql.io.CloudFileNotFoundException`, and `spark.read` raises `AnalysisException` with `PATH_NOT_FOUND`. Paths in the DBFS root are not checked.
- `session_time_zone`: Is `spark.sql.session.timeZone` UTC by default on Databricks, for serverless compute and for clusters? LakePreflight uses UTC. **Checked 2026-12-25:** on serverless it is `Etc/UTC`. Clusters cannot be checked on Free Edition.
- `session_timestamp_collect`: Inside a notebook, does `spark.sql("SELECT TIMESTAMP '2026-12-01 00:00:00' AS t").collect()[0].t` equal `datetime(2026, 12, 1, 0, 0)`? If it does, the notebook's Python turns timestamps into `datetime` values in UTC. LakePreflight's answer depends on the time zone of the computer running the tests: local PySpark gave `00:00` on a computer set to UTC and `09:00` on one set to Tokyo time (seen by hand with PySpark 3.5 and 4.1). **Checked 2026-12-25:** it does, as a `datetime` with no time zone, and the notebook's Python has `TZ` set to `Etc/UTC`.
- `session_ansi`: Is `spark.sql.ansi.enabled` on or off by default on Free Edition? LakePreflight does not set it, so it follows the PySpark version: off on 3.5, on with 4.0 and 4.1 (seen by hand). **Checked 2026-12-25:** it is `true`, so `SELECT 1 / 0` fails with `DIVIDE_BY_ZERO`.
- `sql_sqldf`: Is `_sqldf` set by every `%sql` statement, including ones that return no rows such as `CREATE VIEW`, or only by queries? LakePreflight sets it after every statement, so it holds the result of the last one.
- `sql_named_param`: In a `%sql` cell, does `:name` get the value of the widget `name`, on which runtime versions, and always as a string? LakePreflight fills it in as a string.
- `sql_dollar_param`: Does `'${name}'` in a `%sql` cell still get the widget's value, also inside quotes? LakePreflight raises an error that suggests `:name`.
- `session_get_or_create`: In a notebook, do `SparkSession.builder.getOrCreate()` and `SparkSession.getActiveSession()` return the notebook's own `spark`, so that temp views made through them are the notebook's own? LakePreflight returns the run's own session. **Checked 2026-12-25:** both return the notebook's own `spark`, and temp views made through them are the notebook's own.
