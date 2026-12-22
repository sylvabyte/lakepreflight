import subprocess
import sys


def test_import_does_not_load_pyspark() -> None:
    code = "import sys, lakepreflight.session; sys.exit('pyspark' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or "importing lakepreflight.session loaded pyspark"
