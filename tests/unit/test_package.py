import subprocess
import sys
from importlib.metadata import version

import lakepreflight


def test_version_matches_installed_package() -> None:
    assert lakepreflight.__version__ == version("lakepreflight")


def test_import_does_not_load_pyspark() -> None:
    # A new process, because another test may already have imported PySpark.
    code = "import sys, lakepreflight, lakepreflight.dbutils; sys.exit('pyspark' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or "importing lakepreflight loaded pyspark"
