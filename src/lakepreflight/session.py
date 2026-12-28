"""One local Spark session for the whole test run, with settings that keep tests fast."""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from lakepreflight.errors import SessionError

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

SETTINGS = {
    "spark.master": "local[1]",
    "spark.app.name": "lakepreflight",
    "spark.ui.enabled": "false",
    "spark.sql.shuffle.partitions": "1",
    # Bound to this machine only, so that no network is needed.
    "spark.driver.host": "127.0.0.1",
    "spark.driver.bindAddress": "127.0.0.1",
    # The same on every laptop and in CI.
    "spark.sql.session.timeZone": "UTC",
    # Tables are listed in memory, so Spark creates no metastore_db folder or derby.log.
    "spark.sql.catalogImplementation": "in-memory",
}

_session: "SparkSession | None" = None


def shared_session(*, project: str | os.PathLike[str] | None = None) -> "SparkSession":
    """Return the Spark session for this test run, starting it on the first call.

    `project` is the user's repository, the current folder unless given. Spark never
    keeps tables inside it.
    """
    global _session
    if _session is not None and getattr(_session.sparkContext, "_jsc", None) is not None:
        return _session

    # Imported here, so that importing LakePreflight does not load PySpark.
    from pyspark.sql import SparkSession

    warehouse = tempfile.mkdtemp(prefix="lakepreflight-warehouse-")
    atexit.register(shutil.rmtree, warehouse, ignore_errors=True)
    builder = SparkSession.builder.config("spark.sql.warehouse.dir", warehouse)
    for key, value in SETTINGS.items():
        builder = builder.config(key, value)

    # Spark reads these only while starting, and they are put back afterwards.
    # PYSPARK_PYTHON: the Python for Spark's workers. Otherwise Spark uses whichever
    # `python3` comes first on the PATH.
    # SPARK_LOCAL_IP: this machine's address. Otherwise Spark looks up the machine's name,
    # which fails with no network when the name is not in the hosts file. A value the
    # user set is kept.
    starting = {
        "PYSPARK_PYTHON": sys.executable,
        "SPARK_LOCAL_IP": os.environ.get("SPARK_LOCAL_IP", "127.0.0.1"),
    }
    saved = {name: os.environ.get(name) for name in starting}
    os.environ.update(starting)
    try:
        session = builder.getOrCreate()
    finally:
        for name, before in saved.items():
            if before is None:
                del os.environ[name]
            else:
                os.environ[name] = before

    # If a session was already running, Spark kept its own warehouse instead of ours.
    used = Path((session.conf.get("spark.sql.warehouse.dir") or "").removeprefix("file:"))
    root = Path.cwd() if project is None else Path(project)
    if used.resolve().is_relative_to(root.resolve()):
        raise SessionError(
            f"A Spark session is already running, and it keeps tables in {used}, which is "
            f"inside the project folder {root}. Stop that session before the tests, or start "
            "it with spark.sql.warehouse.dir set to a folder outside the project."
        )
    _session = session
    return session
