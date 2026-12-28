# Databricks notebook source
# MAGIC %md
# MAGIC # LakePreflight contract checks
# MAGIC
# MAGIC Checks how the real `dbutils` and Spark behave for the questions in
# MAGIC `tests/contract/README.md`. Import it into a Databricks workspace, click **Run all**
# MAGIC and copy the JSON that the last cell prints. Each answer's ID matches a line of the README.
# MAGIC
# MAGIC It uses invented data only and never prints a secret's value. It creates the schema
# MAGIC `workspace.lakepreflight_checks` and its volume `scratch` if they are missing, and
# MAGIC removes the files it wrote there at the end.

# COMMAND ----------

import datetime
import json
import os
import platform
import time

from pyspark.sql import SparkSession

CATALOG = "workspace"
SCHEMA = "lakepreflight_checks"
VOLUME = "scratch"
RUN = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}/run"
SCOPE = "lakepreflight_checks"
KEY = "demo_key"
TMP_FILE = "/tmp/lakepreflight_checks.txt"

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
    """Record the answer to one README question, with one outcome per case, run in order."""
    answers[question] = {name: outcome(fn) for name, fn in cases.items()}


def path(*parts):
    return "/".join((RUN, *parts))


def short(text):
    """Show paths inside the run folder as <run>/..., so the output stays short."""
    return text.replace(RUN, "<run>")


def exists(p):
    try:
        dbutils.fs.ls(p)
        return True
    except Exception:
        return False


def names(folder):
    return sorted(e.name for e in dbutils.fs.ls(folder))


spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.{VOLUME}")
if exists(RUN):
    dbutils.fs.rm(RUN, recurse=True)
dbutils.fs.mkdirs(RUN)

# Databricks does not allow creating a widget in the same cell that removed one.
dbutils.widgets.removeAll()

environment = {
    "spark": spark.version,
    "python": platform.python_version(),
    "runtime": os.environ.get("DATABRICKS_RUNTIME_VERSION"),
    "session_class": f"{type(spark).__module__}.{type(spark).__qualname__}",
}

# COMMAND ----------

# MAGIC %md
# MAGIC ## Widgets
# MAGIC
# MAGIC The questions about job parameters and typed values are in `job_notebook.py`.

# COMMAND ----------


def define_and_get(kind, name, default, choices=None):
    def run():
        make = getattr(dbutils.widgets, kind)
        if choices is None:
            make(name, default)
        else:
            make(name, default, choices)
        return dbutils.widgets.get(name)

    return run


def define_twice(kind):
    def run():
        choices = None if kind == "text" else ["first", "second"]
        define_and_get(kind, f"lp_twice_{kind}", "first", choices)()
        return define_and_get(kind, f"lp_twice_{kind}", "second", choices)()

    return run


check(
    "widgets_redefine_default",
    **{kind: define_twice(kind) for kind in ("text", "dropdown", "combobox", "multiselect")},
)
check(
    "widgets_remove_missing",
    remove=lambda: dbutils.widgets.remove("lp_never_defined"),
)
check(
    "widgets_outside_choices",
    dropdown_default_outside=define_and_get("dropdown", "lp_out_dropdown", "c", ["a", "b"]),
    multiselect_default_outside=define_and_get(
        "multiselect", "lp_out_multiselect", "c", ["a", "b"]
    ),
    multiselect_empty_default=define_and_get("multiselect", "lp_empty_multiselect", "", ["a", "b"]),
)
check(
    "widgets_combobox_outside_choices",
    combobox_default_outside=define_and_get("combobox", "lp_out_combobox", "c", ["a", "b"]),
)
check(
    "widgets_non_string",
    text_int_default=define_and_get("text", "lp_int_text", 5),
    dropdown_int_choices=define_and_get("dropdown", "lp_int_choices", "1", [1, 2]),
    dropdown_int_default_and_choices=define_and_get("dropdown", "lp_int_both", 1, [1, 2]),
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Secrets
# MAGIC
# MAGIC Needs the scope `lakepreflight_checks` with the key `demo_key`, holding an invented value.
# MAGIC Without it, every answer here is an error that says the scope is missing. Only the type
# MAGIC of a secret is recorded, never its value.

# COMMAND ----------


def secret_type(scope, key):
    return lambda: type(dbutils.secrets.get(scope, key)).__name__


def fields(item):
    return sorted(a for a in dir(item) if not a.startswith("_"))


def list_shape():
    items = dbutils.secrets.list(SCOPE)
    return {
        "first_type": type(items[0]).__name__ if items else None,
        "first_fields": fields(items[0]) if items else None,
        "our_key_listed": KEY in [getattr(i, "key", None) for i in items],
    }


def list_scopes_shape():
    # Other scopes in the workspace are not recorded, only whether ours is there.
    items = dbutils.secrets.listScopes()
    return {
        "first_type": type(items[0]).__name__ if items else None,
        "first_fields": fields(items[0]) if items else None,
        "our_scope_listed": SCOPE in [getattr(i, "name", None) for i in items],
    }


check(
    "secrets_case",
    exact=secret_type(SCOPE, KEY),
    scope_upper=secret_type(SCOPE.upper(), KEY),
    key_upper=secret_type(SCOPE, KEY.upper()),
)
check("secrets_list_shape", list=list_shape, listScopes=list_scopes_shape)

# COMMAND ----------

# MAGIC %md
# MAGIC ## dbutils.fs
# MAGIC
# MAGIC Everything happens inside the volume's `run` folder, which the last cell removes.

# COMMAND ----------


def ls_shape():
    base = path("ls")
    dbutils.fs.mkdirs(f"{base}/folder")
    dbutils.fs.put(f"{base}/file.txt", "abc")
    entries = dbutils.fs.ls(base)
    folder = next(e for e in entries if e.name.rstrip("/") == "folder")
    file = next(e for e in entries if e.name == "file.txt")
    of_file = dbutils.fs.ls(f"{base}/file.txt")
    now_ms = time.time() * 1000
    return {
        "folder_name": folder.name,
        "folder_path": short(folder.path),
        "folder_size": folder.size,
        "file_size": file.size,
        "modification_time_is_ms": abs(file.modificationTime - now_ms) < 86_400_000,
        "ls_of_file": [short(e.path) for e in of_file],
    }


def folder_op(op, empty):
    def run():
        src = path("no_recurse", f"{op}_{'empty' if empty else 'full'}")
        dst = f"{src}_target"
        dbutils.fs.mkdirs(src)
        if not empty:
            dbutils.fs.put(f"{src}/a.txt", "abc")
        returned = dbutils.fs.rm(src) if op == "rm" else getattr(dbutils.fs, op)(src, dst)
        return {"returned": returned, "source_left": exists(src), "target_made": exists(dst)}

    return run


def file_onto(op, target_is_folder):
    def run():
        base = path("onto", f"{op}_{'folder' if target_is_folder else 'file'}")
        src, dst = f"{base}/source.txt", f"{base}/target"
        dbutils.fs.put(src, "new")
        if target_is_folder:
            dbutils.fs.mkdirs(dst)
        else:
            dbutils.fs.put(dst, "old")
        returned = getattr(dbutils.fs, op)(src, dst)
        found = names(dst) if target_is_folder else dbutils.fs.head(dst)
        return {"returned": returned, "target_now": found}

    return run


def file_into_taken(op, taken_by):
    """Put a file into a folder that already holds a file or folder with the same name."""

    def run():
        base = path("taken", f"{op}_{taken_by}")
        src, dst = f"{base}/source.txt", f"{base}/target"
        inside = f"{dst}/source.txt"
        dbutils.fs.put(src, "new")
        if taken_by == "file":
            dbutils.fs.put(inside, "old")
        else:
            dbutils.fs.put(f"{inside}/inner.txt", "old")
        returned = getattr(dbutils.fs, op)(src, dst)
        if taken_by == "file":
            found = dbutils.fs.head(inside)
        else:
            found = [short(e.path) for e in dbutils.fs.ls(inside)]
        return {"returned": returned, "source_left": exists(src), "inside_now": found}

    return run


def listed_path():
    """The path of prefix/a.txt as dbutils.fs.ls gives it."""
    dbutils.fs.put(path("prefix", "a.txt"), "abc", True)
    return next(e.path for e in dbutils.fs.ls(path("prefix")) if e.name == "a.txt")


def with_prefix(*parts):
    return "dbfs:" + path(*parts)


def cp_from_prefix():
    returned = dbutils.fs.cp(with_prefix("prefix", "a.txt"), path("prefix", "b.txt"))
    return {"returned": returned, "read_back": dbutils.fs.head(path("prefix", "b.txt"))}


def put_with_prefix():
    returned = dbutils.fs.put(with_prefix("prefix", "c.txt"), "def", True)
    return {"returned": returned, "read_back": dbutils.fs.head(path("prefix", "c.txt"))}


def spark_write_with_prefix():
    frame = spark.createDataFrame([("ghi",)], ["value"])
    frame.write.mode("overwrite").text(with_prefix("prefix", "out"))
    return [r.value for r in spark.read.text(path("prefix", "out")).collect()]


def cp_recurse_merge():
    src, dst = path("merge", "source"), path("merge", "target")
    dbutils.fs.put(f"{src}/a.txt", "new a")
    dbutils.fs.put(f"{src}/b.txt", "new b")
    dbutils.fs.put(f"{dst}/b.txt", "old b")
    dbutils.fs.put(f"{dst}/c.txt", "old c")
    returned = dbutils.fs.cp(src, dst, recurse=True)
    return {
        "returned": returned,
        "target_now": names(dst),
        "b_now": dbutils.fs.head(f"{dst}/b.txt"),
    }


def put_parents():
    target = path("put", "missing", "parents", "file.txt")
    return {"returned": dbutils.fs.put(target, "abc"), "made": exists(target)}


def head_default():
    # 65,535 one-byte characters, then the two-byte "é" across the 65,536-byte mark.
    target = path("head", "long.txt")
    dbutils.fs.put(target, "a" * 65_535 + "é" + "bcd")
    text = dbutils.fs.head(target)
    return {"length": len(text), "last_3": text[-3:]}


def missing_error(fn):
    def run():
        try:
            fn()
        except Exception as e:
            text = f"{type(e).__name__}: {e}"
            return {
                "has_java_io_FileNotFoundException": "java.io.FileNotFoundException" in text,
                "error": short(text)[:300],
            }
        return "no error"

    return run


check("fs_ls_shape", ls=ls_shape)
check(
    "fs_return_values",
    mkdirs=lambda: dbutils.fs.mkdirs(path("returns")),
    put=lambda: dbutils.fs.put(path("returns", "a.txt"), "abc"),
    cp=lambda: dbutils.fs.cp(path("returns", "a.txt"), path("returns", "b.txt")),
    mv=lambda: dbutils.fs.mv(path("returns", "b.txt"), path("returns", "c.txt")),
    rm=lambda: dbutils.fs.rm(path("returns", "c.txt")),
)
check(
    "fs_folder_without_recurse",
    **{
        f"{op}_{'empty' if empty else 'full'}": folder_op(op, empty)
        for op in ("cp", "mv", "rm")
        for empty in (False, True)
    },
)
check(
    "fs_rm_missing",
    rm=lambda: dbutils.fs.rm(path("missing.txt")),
    rm_recurse=lambda: dbutils.fs.rm(path("missing_folder"), recurse=True),
)
check(
    "fs_file_onto_existing",
    cp_onto_folder=file_onto("cp", True),
    mv_onto_folder=file_onto("mv", True),
    cp_onto_file=file_onto("cp", False),
    mv_onto_file=file_onto("mv", False),
)
check(
    "fs_file_into_folder_name_taken",
    **{
        f"{op}_name_taken_by_{taken_by}": file_into_taken(op, taken_by)
        for op in ("cp", "mv")
        for taken_by in ("file", "folder")
    },
)
check(
    "fs_volumes_dbfs_prefix",
    listed=lambda: short(listed_path()),
    head_of_listed_path=lambda: dbutils.fs.head(listed_path()),
    ls_with_prefix=lambda: sorted(short(e.path) for e in dbutils.fs.ls(with_prefix("prefix"))),
    cp_from_prefix=cp_from_prefix,
    put_with_prefix=put_with_prefix,
    spark_read_listed_path=lambda: [r.value for r in spark.read.text(listed_path()).collect()],
    spark_write_with_prefix=spark_write_with_prefix,
)
check("fs_cp_recurse_merge", cp=cp_recurse_merge)
check("fs_put_parents", put=put_parents)
check(
    "fs_head",
    default=head_default,
    max_bytes_4=lambda: dbutils.fs.head(path("head", "long.txt"), 4),
)
check(
    "fs_missing_error_text",
    ls=missing_error(lambda: dbutils.fs.ls(path("missing"))),
    head=missing_error(lambda: dbutils.fs.head(path("missing.txt"))),
    spark_read=missing_error(lambda: spark.read.text(path("missing.txt")).collect()),
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Paths without a scheme
# MAGIC
# MAGIC Writes a file to the driver's local `/tmp` with Python, then asks `dbutils.fs` and Spark
# MAGIC for the same path. If they find it, a path without a scheme means the local disk.

# COMMAND ----------

with open(TMP_FILE, "w", encoding="utf-8") as f:
    f.write("local disk\n")

check(
    "paths_no_scheme",
    python_open=lambda: open(TMP_FILE, encoding="utf-8").read(),
    dbutils_fs_head=lambda: dbutils.fs.head(TMP_FILE),
    dbutils_fs_head_file_scheme=lambda: dbutils.fs.head(f"file:{TMP_FILE}"),
    spark_read_text=lambda: [r.value for r in spark.read.text(TMP_FILE).collect()],
)
os.remove(TMP_FILE)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Relative paths
# MAGIC
# MAGIC Writes a file next to this notebook with Python, then asks `dbutils.fs` and Spark for the
# MAGIC same relative path. Errors show which path each one tried. This notebook's folder is
# MAGIC recorded as `<notebook folder>`.

# COMMAND ----------

RELATIVE = "lakepreflight_relative.txt"
here = os.getcwd()
with open(RELATIVE, "w", encoding="utf-8") as f:
    f.write("notebook folder\n")

check(
    "paths_relative",
    python_open=lambda: open(RELATIVE, encoding="utf-8").read(),
    dbutils_fs_head=lambda: dbutils.fs.head(RELATIVE),
    dbutils_fs_ls=lambda: [e.path for e in dbutils.fs.ls(RELATIVE)],
    spark_read_text=lambda: [r.value for r in spark.read.text(RELATIVE).collect()],
)
os.remove(RELATIVE)
answers["paths_relative"] = json.loads(
    json.dumps(answers["paths_relative"]).replace(here, "<notebook folder>")
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Session
# MAGIC
# MAGIC The questions about `_sqldf` and widget values in SQL are in `sql_notebook.py`.

# COMMAND ----------


def timestamp_collect():
    t = spark.sql("SELECT TIMESTAMP '2026-12-01 00:00:00' AS t").collect()[0].t
    return {
        "repr": repr(t),
        "equals_midnight": t == datetime.datetime(2026, 12, 1, 0, 0),
        "tzinfo": repr(t.tzinfo),
    }


def same_session(get_session, view):
    def run():
        other = get_session()
        if other is None:
            return "returned None"
        other.sql("SELECT 1 AS x").createOrReplaceTempView(view)
        seen = spark.catalog.tableExists(view)
        spark.catalog.dropTempView(view)
        return {"is_spark": other is spark, "view_seen_by_spark": seen}

    return run


check("session_time_zone", value=lambda: spark.conf.get("spark.sql.session.timeZone"))
check(
    "session_timestamp_collect",
    collect=timestamp_collect,
    python_time_zone=lambda: {"TZ": os.environ.get("TZ"), "tzname": list(time.tzname)},
)
check(
    "session_ansi",
    value=lambda: spark.conf.get("spark.sql.ansi.enabled"),
    divide_by_zero=lambda: spark.sql("SELECT 1 / 0 AS x").collect()[0].x,
)
check(
    "session_get_or_create",
    builder_get_or_create=same_session(SparkSession.builder.getOrCreate, "lp_view_builder"),
    get_active_session=same_session(SparkSession.getActiveSession, "lp_view_active"),
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean up and print the answers

# COMMAND ----------

dbutils.fs.rm(RUN, recurse=True)
dbutils.widgets.removeAll()

print(
    json.dumps(
        {
            "notebook": "contract_notebook",
            "date": datetime.date.today().isoformat(),
            "environment": environment,
            "answers": answers,
        },
        indent=2,
        ensure_ascii=False,
    )
)
