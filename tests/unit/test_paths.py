import subprocess
import sys
from pathlib import Path

import pytest

from lakepreflight.errors import LakePreflightError, PathMappingError, UnsupportedFeatureError
from lakepreflight.paths import PathMap, check_sql_paths

RAW = "abfss://raw@acct.dfs.core.windows.net"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Stands in for the user's repository, which holds committed test data."""
    folder = tmp_path / "project"
    (folder / "tests" / "data").mkdir(parents=True)
    return folder


@pytest.fixture
def out(tmp_path: Path) -> Path:
    """Stands in for pytest's `tmp_path`: outside the project, so safe to write to."""
    return tmp_path / "out"


def test_mapped_path_becomes_the_local_path(project: Path, out: Path) -> None:
    paths = PathMap({f"{RAW}/orders": out}, project=project)
    assert paths.local(f"{RAW}/orders/2026/12.csv") == out.resolve() / "2026" / "12.csv"


def test_path_equal_to_a_key_becomes_its_target(project: Path) -> None:
    paths = PathMap({f"{RAW}/orders": "tests/data/orders.csv"}, project=project)
    assert paths.local(f"{RAW}/orders") == project.resolve() / "tests" / "data" / "orders.csv"


def test_longest_matching_key_wins(project: Path, out: Path) -> None:
    paths = PathMap({RAW: out / "all", f"{RAW}/orders": out / "orders"}, project=project)
    assert paths.local(f"{RAW}/orders/a.csv") == out.resolve() / "orders" / "a.csv"
    assert paths.local(f"{RAW}/stores/b.csv") == out.resolve() / "all" / "stores" / "b.csv"


def test_keys_match_whole_path_segments_only(project: Path, out: Path) -> None:
    paths = PathMap({f"{RAW}/orders": out}, project=project)
    with pytest.raises(PathMappingError, match="orders_old"):
        paths.local(f"{RAW}/orders_old/a.csv")


@pytest.mark.parametrize(
    "key", [f"{RAW}/orders/", f"{RAW}/orders//", f"{RAW}//orders"], ids=["slash", "two", "double"]
)
def test_extra_slashes_in_a_key_still_match(project: Path, out: Path, key: str) -> None:
    paths = PathMap({key: out}, project=project)
    expected = out.resolve() / "2026" / "a.csv"
    assert paths.local(f"{RAW}/orders/2026/a.csv") == expected
    assert paths.local(f"{RAW}/orders//2026/a.csv") == expected
    assert paths.local(f"{RAW}/orders/2026/") == out.resolve() / "2026"


@pytest.mark.parametrize(
    ("key", "path"),
    [
        ("dbfs:/", "dbfs:/sales/a.csv"),
        ("dbfs:", "dbfs:/sales/a.csv"),
        ("/Volumes/", "/Volumes/sales/a.csv"),
        ("s3://", "s3://sales/a.csv"),
    ],
)
def test_a_key_can_map_a_whole_storage_root(project: Path, out: Path, key: str, path: str) -> None:
    paths = PathMap({key: out}, project=project)
    assert paths.local(path) == out.resolve() / "sales" / "a.csv"


@pytest.mark.parametrize(
    "path",
    [
        f"{RAW}/orders",
        "s3://bucket/orders",
        "gs://bucket/orders",
        "wasbs://raw@acct.blob.core.windows.net/orders",
        "abfs://raw@acct.dfs.core.windows.net/orders",
        "s3a://bucket/orders",
        "dbfs:/orders",
        "/Volumes/main/sales/raw/orders",
        "/mnt/raw/orders",
    ],
)
def test_unmapped_cloud_path_is_an_error_that_says_what_to_do(project: Path, path: str) -> None:
    with pytest.raises(PathMappingError) as caught:
        PathMap({}, project=project).local(path)
    message = str(caught.value)
    assert repr(path) in message
    assert "paths=" in message


# Databricks lists /Volumes/... as dbfs:/Volumes/... (contract: fs_ls_shape, 2026-12-25).
@pytest.mark.parametrize("key", ["/Volumes/main/raw/files", "dbfs:/Volumes/main/raw/files"])
@pytest.mark.parametrize(
    "path", ["/Volumes/main/raw/files/a.csv", "dbfs:/Volumes/main/raw/files/a.csv"]
)
def test_volume_paths_match_with_or_without_dbfs(
    project: Path, out: Path, key: str, path: str
) -> None:
    paths = PathMap({key: out}, project=project)
    assert paths.local(path) == out.resolve() / "a.csv"
    assert paths.local(path, write=True) == out.resolve() / "a.csv"


def test_longest_key_wins_across_both_volume_spellings(project: Path, out: Path) -> None:
    paths = PathMap({"dbfs:": out / "dbfs", "/Volumes/main": out / "main"}, project=project)
    assert paths.local("dbfs:/Volumes/main/a.csv") == out.resolve() / "main" / "a.csv"
    assert paths.local("dbfs:/other/b.csv") == out.resolve() / "dbfs" / "other" / "b.csv"


@pytest.mark.parametrize(
    "path",
    [
        "dbfs:/Volumes/main/other/a.csv",
        "dbfs:/Volumesx/main/raw/files/a.csv",
        "dbfs:/Volumes/main/raw/files/../../other/a.csv",
    ],
    ids=["unmapped", "lookalike", "parent-steps"],
)
def test_volume_paths_with_dbfs_follow_the_same_rules(project: Path, out: Path, path: str) -> None:
    paths = PathMap({"/Volumes/main/raw/files": out}, project=project)
    with pytest.raises(PathMappingError):
        paths.local(path)


def test_parent_folder_steps_are_refused(project: Path, out: Path) -> None:
    # Otherwise a path could reach files outside the mapped folder.
    paths = PathMap({f"{RAW}/orders": out}, project=project)
    with pytest.raises(PathMappingError, match=r"\.\."):
        paths.local(f"{RAW}/orders/../../secrets.txt")


def test_file_path_is_read_from_where_it_is(project: Path, tmp_path: Path) -> None:
    paths = PathMap({}, project=project)
    assert paths.local(f"file:{tmp_path}/data.csv") == tmp_path.resolve() / "data.csv"


# Contract: paths_no_scheme, checked on Databricks on 2026-12-25. Databricks reads such a
# path from the DBFS root, never from the computer's own disk.
@pytest.mark.parametrize(
    "path", ["/tmp/orders.csv", "/Workspace/Shared/orders.csv", "/dbfs/tmp/orders.csv"]
)
@pytest.mark.parametrize("write", [False, True])
def test_unmapped_path_without_a_scheme_is_an_error(project: Path, path: str, write: bool) -> None:
    with pytest.raises(PathMappingError) as caught:
        PathMap({}, project=project).local(path, write=write)
    message = str(caught.value)
    assert repr(path) in message
    assert "DBFS" in message
    assert "paths=" in message


def test_path_without_a_scheme_can_be_mapped(project: Path, out: Path) -> None:
    paths = PathMap({"/tmp/orders.csv": out / "orders.csv"}, project=project)
    assert paths.local("/tmp/orders.csv") == out.resolve() / "orders.csv"


def test_relative_mapping_target_is_inside_the_project(project: Path) -> None:
    paths = PathMap({f"{RAW}/orders": "tests/data"}, project=project)
    assert paths.local(f"{RAW}/orders/a.csv") == project.resolve() / "tests" / "data" / "a.csv"


# Contract: paths_relative, checked on Databricks on 2026-12-26. dbutils.fs reads a relative
# path from the DBFS root and spark.read refuses it, so it never means a file in the project.
@pytest.mark.parametrize("path", ["orders.csv", "./data/orders.csv", "tests/data/b.csv"])
@pytest.mark.parametrize("write", [False, True])
def test_unmapped_relative_path_is_an_error(project: Path, path: str, write: bool) -> None:
    # tests/data/b.csv is inside a mapped folder, and is still refused.
    paths = PathMap({f"{RAW}/orders": "tests/data"}, project=project)
    with pytest.raises(PathMappingError) as caught:
        paths.local(path, write=write)
    message = str(caught.value)
    assert repr(path) in message
    assert "relative" in message
    assert "paths=" in message


def test_relative_path_can_be_mapped(project: Path, out: Path) -> None:
    paths = PathMap({"data/orders.csv": out / "orders.csv"}, project=project)
    assert paths.local("data/orders.csv") == out.resolve() / "orders.csv"


def test_each_path_is_redirected_only_once(project: Path, out: Path) -> None:
    paths = PathMap({f"{RAW}/orders": out}, project=project)
    once = paths.local(f"{RAW}/orders/a.csv")
    assert paths.local(once) == once
    assert paths.local(str(once), write=True) == once


def test_mapped_folder_under_mnt_c_is_local(tmp_path: Path) -> None:
    # On WSL2, Windows folders appear under /mnt/c/, and /mnt/ is also a Databricks path.
    project = Path("/mnt/c/Nexus/lakepreflight")
    data = project / "tests" / "data"
    paths = PathMap({f"{RAW}/orders": data, "/mnt/raw": tmp_path}, project=project)
    resolved = data.resolve()
    assert paths.local(f"{RAW}/orders/a.csv") == resolved / "a.csv"
    assert paths.local(str(data / "a.csv")) == resolved / "a.csv"
    assert paths.local("/mnt/raw/b.csv") == tmp_path.resolve() / "b.csv"
    with pytest.raises(PathMappingError):
        paths.local("/mnt/c/Nexus/other/a.csv")


def test_write_inside_a_mapped_folder_outside_the_project_works(project: Path, out: Path) -> None:
    paths = PathMap({f"{RAW}/gold": out}, project=project)
    assert paths.local(f"{RAW}/gold/sales", write=True) == out.resolve() / "sales"


def test_write_to_an_unmapped_local_path_is_an_error(project: Path, tmp_path: Path) -> None:
    # A file: path, because a path that starts with "/" means DBFS and a relative one is
    # refused before the write rule. as_posix() gives file:C:/... on Windows.
    with pytest.raises(PathMappingError, match="only inside a mapped folder"):
        PathMap({}, project=project).local("file:" + (tmp_path / "anywhere").as_posix(), write=True)


@pytest.mark.parametrize("where", ["tests/data/orders.csv", "tests/data", "."])
def test_write_inside_the_project_is_an_error(project: Path, where: str) -> None:
    # The project holds committed test data, which a test must never change.
    paths = PathMap({f"{RAW}/orders": where}, project=project)
    with pytest.raises(PathMappingError) as caught:
        paths.local(f"{RAW}/orders", write=True)
    message = str(caught.value)
    assert "project folder" in message
    assert "tmp_path" in message
    assert paths.local(f"{RAW}/orders") == (project / where).resolve()  # reading is fine


def test_write_cannot_reach_the_project_through_a_symbolic_link(project: Path, out: Path) -> None:
    out.mkdir()
    try:
        (out / "link").symlink_to(project / "tests" / "data", target_is_directory=True)
    except OSError:  # Windows may need extra permission to create one
        pytest.skip("this machine cannot create symbolic links")
    paths = PathMap({f"{RAW}/gold": out}, project=project)
    with pytest.raises(PathMappingError, match="project folder"):
        paths.local(f"{RAW}/gold/link/orders.csv", write=True)


@pytest.mark.parametrize("key", ["", 7])
def test_mapping_key_that_is_not_a_path_is_an_error(project: Path, key: object) -> None:
    with pytest.raises(PathMappingError, match="key"):
        PathMap({key: "tests/data"}, project=project)  # type: ignore[dict-item]


def test_mapping_error_can_be_caught_as_a_lakepreflight_error() -> None:
    assert issubclass(PathMappingError, LakePreflightError)


def test_import_does_not_load_pyspark() -> None:
    code = "import sys, lakepreflight.paths; sys.exit('pyspark' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or "importing lakepreflight.paths loaded pyspark"


@pytest.mark.parametrize(
    ("sql", "path"),
    [
        ("SELECT * FROM csv.`abfss://raw@acct/orders`", "abfss://raw@acct/orders"),
        ("SELECT * FROM parquet.`/tmp/orders`", "/tmp/orders"),
        ("SELECT * FROM DELTA . `dbfs:/orders`", "dbfs:/orders"),
        ("SELECT * FROM json.`orders.json` JOIN text.`notes.txt`", "orders.json"),
        ("SELECT * FROM binaryFile.`/Volumes/main/raw/files`", "/Volumes/main/raw/files"),
        ("CREATE TABLE t (n INT) LOCATION 'abfss://gold@acct/t'", "abfss://gold@acct/t"),
        ('CREATE TABLE t USING csv location "/mnt/raw/t"', "/mnt/raw/t"),
        ("CREATE TABLE t USING csv OPTIONS (header 'true', path 's3://b/t')", "s3://b/t"),
        ("CREATE TABLE t USING csv OPTIONS (path = 's3://b/t')", "s3://b/t"),
        ("SELECT * FROM read_files('abfss://raw@acct/orders')", "abfss://raw@acct/orders"),
        ("SELECT * FROM cloud_files(\"/mnt/raw\", 'csv')", "/mnt/raw"),
        (
            "COPY INTO orders FROM 'abfss://raw@acct/orders' FILEFORMAT = CSV",
            "abfss://raw@acct/orders",
        ),
        ("INSERT OVERWRITE DIRECTORY '/tmp/out' USING csv SELECT 1", "/tmp/out"),
        ("LOAD DATA INPATH '/tmp/orders.csv' INTO TABLE orders", "/tmp/orders.csv"),
        (r"SELECT * FROM read_files(r'C:\data')", r"C:\data"),
    ],
)
def test_path_inside_sql_text_is_an_error_that_says_what_to_do(sql: str, path: str) -> None:
    with pytest.raises(UnsupportedFeatureError) as caught:
        check_sql_paths(sql)
    message = str(caught.value)
    assert f"SQL uses the path {path!r}" in message
    assert "cannot redirect" in message
    assert "spark.read" in message


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM `sales`.`orders`",
        "SELECT * FROM orders.`a/b`",  # a column with / in its name, not a path
        "SELECT qty / price AS `qty/price` FROM orders",
        "SELECT 'abfss://raw@acct/orders' AS source",
        "SELECT * FROM orders WHERE location = 'north' AND path = '/tmp'",
        "SELECT 'LOCATION', \"read_files('x')\" FROM orders",
        "-- SELECT * FROM csv.`abfss://raw@acct/orders`\nSELECT 1",
        "SELECT /* LOCATION 'abfss://gold@acct/t' */ 1",
        "SELECT * FROM csv_orders",
        "CREATE TABLE t USING csv OPTIONS (header 'true')",
    ],
)
def test_sql_without_paths_is_fine(sql: str) -> None:
    check_sql_paths(sql)
