import os
import subprocess
import sys
from pathlib import Path

import pytest

from lakepreflight.dbutils.fs import FileInfo, Fs
from lakepreflight.errors import (
    FileSystemError,
    LakePreflightError,
    PathMappingError,
    UnsupportedFeatureError,
)
from lakepreflight.paths import PathMap

RAW = "abfss://raw@acct.dfs.core.windows.net"  # mapped to committed test data
GOLD = "abfss://gold@acct.dfs.core.windows.net"  # mapped to a temporary folder


@pytest.fixture
def project(tmp_path: Path) -> Path:
    data = tmp_path / "project" / "tests" / "data"
    data.mkdir(parents=True)
    (data / "orders.csv").write_bytes(b"store,qty\nnorth,2\n")
    return tmp_path / "project"


@pytest.fixture
def out(tmp_path: Path) -> Path:
    folder = tmp_path / "out"
    folder.mkdir()
    return folder


@pytest.fixture
def fs(project: Path, out: Path) -> Fs:
    return Fs(PathMap({RAW: project / "tests" / "data", GOLD: out}, project=project))


def make(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# ls


def test_ls_lists_files_and_folders_with_the_notebook_paths(fs: Fs, out: Path) -> None:
    os.utime(make(out / "sales" / "b.csv", b"12345"), ns=(0, 1_700_000_000_123_456_789))
    (out / "sales" / "2026").mkdir()
    make(out / "sales" / "_SUCCESS", b"")
    make(out / "sales" / ".b.csv.crc", b"ab")
    found = fs.ls(f"{GOLD}/sales")
    assert [(f.path, f.name, f.size) for f in found] == [
        (f"{GOLD}/sales/.b.csv.crc", ".b.csv.crc", 2),
        (f"{GOLD}/sales/2026/", "2026/", 0),
        (f"{GOLD}/sales/_SUCCESS", "_SUCCESS", 0),
        (f"{GOLD}/sales/b.csv", "b.csv", 5),
    ]
    assert found[3].modificationTime == 1_700_000_000_123  # milliseconds
    assert all(isinstance(f, FileInfo) for f in found)


def test_ls_paths_can_be_used_again(fs: Fs, out: Path) -> None:
    make(out / "a.csv", b"hello")
    (found,) = fs.ls(f"{GOLD}/")
    assert found.path == f"{GOLD}/a.csv"
    assert fs.head(found.path) == "hello"


def test_ls_of_a_file_gives_that_file(fs: Fs) -> None:
    (found,) = fs.ls(f"{RAW}/orders.csv")
    assert (found.path, found.name, found.size) == (f"{RAW}/orders.csv", "orders.csv", 18)


VOLUME = "/Volumes/main/default/files"


@pytest.fixture
def volume_fs(project: Path, out: Path) -> Fs:
    return Fs(PathMap({VOLUME: out}, project=project))


# Contract: fs_ls_shape, checked on Databricks on 2026-12-25.
def test_ls_of_a_volume_gives_dbfs_paths(volume_fs: Fs, out: Path) -> None:
    make(out / "a.csv")
    (out / "sub").mkdir()
    found = volume_fs.ls(VOLUME)
    assert [(f.path, f.name) for f in found] == [
        (f"dbfs:{VOLUME}/a.csv", "a.csv"),
        (f"dbfs:{VOLUME}/sub/", "sub/"),
    ]
    assert [f.path for f in volume_fs.ls(f"{VOLUME}/a.csv")] == [f"dbfs:{VOLUME}/a.csv"]
    assert [f.path for f in volume_fs.ls(f"dbfs:{VOLUME}")][0] == f"dbfs:{VOLUME}/a.csv"


def test_paths_from_ls_of_a_volume_work_in_other_calls(volume_fs: Fs, out: Path) -> None:
    make(out / "a.csv", b"abc")
    listed = volume_fs.ls(VOLUME)[0].path
    assert volume_fs.head(listed) == "abc"
    assert volume_fs.cp(listed, f"dbfs:{VOLUME}/copy.csv") is True
    assert (out / "copy.csv").read_bytes() == b"abc"


# Contract: paths_no_scheme, checked on Databricks on 2026-12-25.
@pytest.mark.parametrize("call", ["ls", "head", "rm"])
def test_unmapped_path_without_a_scheme_is_an_error(fs: Fs, call: str) -> None:
    with pytest.raises(PathMappingError, match="DBFS"):
        getattr(fs, call)("/tmp/orders.csv")


# Contract: paths_relative, checked on Databricks on 2026-12-26.
@pytest.mark.parametrize("call", ["ls", "head", "rm"])
def test_unmapped_relative_path_is_an_error(fs: Fs, call: str) -> None:
    with pytest.raises(PathMappingError, match="relative"):
        getattr(fs, call)("orders.csv")


def test_ls_of_an_unmapped_volume_is_an_error(volume_fs: Fs) -> None:
    with pytest.raises(PathMappingError):
        volume_fs.ls("dbfs:/Volumes/main/other/files")


def test_ls_of_an_empty_folder_is_empty(fs: Fs) -> None:
    assert fs.ls(GOLD) == []


def test_ls_of_a_missing_path_is_an_error(fs: Fs) -> None:
    with pytest.raises(FileSystemError) as caught:
        fs.ls(f"{GOLD}/missing")
    # Notebooks often look for this text to tell a missing path from other errors.
    assert "java.io.FileNotFoundException" in str(caught.value)
    assert repr(f"{GOLD}/missing") in str(caught.value)


def test_ls_of_an_unmapped_path_is_an_error(fs: Fs) -> None:
    with pytest.raises(PathMappingError):
        fs.ls("s3://elsewhere/orders")


# head


def test_head_returns_the_start_of_a_file_as_text(fs: Fs) -> None:
    assert fs.head(f"{RAW}/orders.csv") == "store,qty\nnorth,2\n"
    assert fs.head(f"{RAW}/orders.csv", 5) == "store"
    assert fs.head(f"{RAW}/orders.csv", maxBytes=9) == "store,qty"


def test_head_reads_65536_bytes_by_default(fs: Fs, out: Path) -> None:
    make(out / "big.txt", b"a" * 70_000)
    assert len(fs.head(f"{GOLD}/big.txt")) == 65_536


def test_head_that_cuts_a_character_in_half_does_not_fail(fs: Fs, out: Path) -> None:
    make(out / "city.txt", "München".encode())
    assert fs.head(f"{GOLD}/city.txt", 2) == "M\ufffd"


@pytest.mark.parametrize("size", [0, -1, "10", 1.5])
def test_head_needs_a_positive_whole_number_of_bytes(fs: Fs, size: object) -> None:
    with pytest.raises(FileSystemError, match="maxBytes"):
        fs.head(f"{RAW}/orders.csv", size)  # type: ignore[arg-type]


def test_head_of_a_folder_is_an_error(fs: Fs) -> None:
    with pytest.raises(FileSystemError, match="is a folder"):
        fs.head(RAW)


def test_head_of_a_missing_file_is_an_error(fs: Fs) -> None:
    with pytest.raises(FileSystemError, match="java.io.FileNotFoundException"):
        fs.head(f"{GOLD}/missing.txt")


# put


def test_put_writes_a_file_and_the_folders_above_it(fs: Fs, out: Path) -> None:
    assert fs.put(f"{GOLD}/notes/today.txt", "line 1\nline 2\n") is True
    # Bytes, so that Windows line endings would show up here.
    assert (out / "notes" / "today.txt").read_bytes() == b"line 1\nline 2\n"


def test_put_does_not_replace_a_file_unless_told_to(fs: Fs, out: Path) -> None:
    make(out / "a.txt", b"old")
    with pytest.raises(FileSystemError, match="overwrite=True"):
        fs.put(f"{GOLD}/a.txt", "new")
    assert (out / "a.txt").read_bytes() == b"old"
    assert fs.put(f"{GOLD}/a.txt", "new", overwrite=True) is True
    assert (out / "a.txt").read_bytes() == b"new"


def test_put_needs_text(fs: Fs) -> None:
    with pytest.raises(FileSystemError, match="contents must be a string"):
        fs.put(f"{GOLD}/a.txt", b"bytes")  # type: ignore[arg-type]


def test_put_over_a_folder_is_an_error(fs: Fs, out: Path) -> None:
    (out / "folder").mkdir()
    with pytest.raises(FileSystemError, match="is a folder"):
        fs.put(f"{GOLD}/folder", "x", overwrite=True)


def test_put_into_the_project_is_an_error(fs: Fs, project: Path) -> None:
    with pytest.raises(PathMappingError, match="project folder"):
        fs.put(f"{RAW}/orders.csv", "changed", overwrite=True)
    assert (project / "tests" / "data" / "orders.csv").read_bytes() == b"store,qty\nnorth,2\n"


# mkdirs


def test_mkdirs_makes_every_missing_folder(fs: Fs, out: Path) -> None:
    assert fs.mkdirs(f"{GOLD}/a/b/c") is True
    assert (out / "a" / "b" / "c").is_dir()
    assert fs.mkdirs(f"{GOLD}/a/b/c") is True  # already there is fine


def test_mkdirs_over_a_file_is_an_error(fs: Fs, out: Path) -> None:
    make(out / "a")
    with pytest.raises(FileSystemError, match="is a file"):
        fs.mkdirs(f"{GOLD}/a/b")


def test_mkdirs_in_the_project_is_an_error(fs: Fs) -> None:
    with pytest.raises(PathMappingError, match="project folder"):
        fs.mkdirs(f"{RAW}/new")


# rm


def test_rm_deletes_a_file(fs: Fs, out: Path) -> None:
    make(out / "a.csv")
    assert fs.rm(f"{GOLD}/a.csv") is True
    assert not (out / "a.csv").exists()


def test_rm_deletes_a_folder_only_with_recurse(fs: Fs, out: Path) -> None:
    make(out / "sales" / "a.csv")
    with pytest.raises(FileSystemError, match="recurse=True"):
        fs.rm(f"{GOLD}/sales")
    assert (out / "sales" / "a.csv").exists()
    assert fs.rm(f"{GOLD}/sales", recurse=True) is True
    assert not (out / "sales").exists()


# Contract: fs_folder_without_recurse, checked on Databricks on 2026-12-25.
def test_rm_deletes_an_empty_folder_without_recurse(fs: Fs, out: Path) -> None:
    (out / "empty").mkdir()
    assert fs.rm(f"{GOLD}/empty") is True
    assert not (out / "empty").exists()


def test_rm_of_an_empty_folder_in_the_project_is_an_error(fs: Fs, project: Path) -> None:
    (project / "tests" / "data" / "empty").mkdir()
    with pytest.raises(PathMappingError, match="project folder"):
        fs.rm(f"{RAW}/empty")
    assert (project / "tests" / "data" / "empty").exists()


# Contract: fs_rm_missing, checked on Databricks on 2026-12-25.
@pytest.mark.parametrize("recurse", [False, True])
def test_rm_of_a_missing_path_returns_false(fs: Fs, recurse: bool) -> None:
    assert fs.rm(f"{GOLD}/missing", recurse=recurse) is False


def test_rm_of_a_missing_path_in_the_project_is_an_error(fs: Fs) -> None:
    with pytest.raises(PathMappingError, match="project folder"):
        fs.rm(f"{RAW}/missing")


def test_rm_of_a_missing_unmapped_path_is_an_error(fs: Fs) -> None:
    with pytest.raises(PathMappingError):
        fs.rm("abfss://other@acct.dfs.core.windows.net/missing")


def test_rm_in_the_project_is_an_error(fs: Fs, project: Path) -> None:
    with pytest.raises(PathMappingError, match="project folder"):
        fs.rm(f"{RAW}/orders.csv")
    assert (project / "tests" / "data" / "orders.csv").exists()


def test_rm_does_not_follow_a_link_into_the_project(fs: Fs, out: Path, project: Path) -> None:
    try:
        (out / "link").symlink_to(project / "tests" / "data", target_is_directory=True)
    except OSError:  # Windows may need extra permission to create one
        pytest.skip("this machine cannot create symbolic links")
    with pytest.raises(PathMappingError, match="project folder"):
        fs.rm(f"{GOLD}/link", recurse=True)
    assert (project / "tests" / "data" / "orders.csv").exists()


# cp


def test_cp_copies_a_file_from_test_data_to_a_new_place(fs: Fs, out: Path) -> None:
    assert fs.cp(f"{RAW}/orders.csv", f"{GOLD}/copy/orders.csv") is True
    assert (out / "copy" / "orders.csv").read_bytes() == b"store,qty\nnorth,2\n"


def test_cp_copies_a_folder_only_with_recurse(fs: Fs, out: Path) -> None:
    make(out / "a" / "b" / "c.csv", b"c")
    with pytest.raises(FileSystemError, match="recurse=True"):
        fs.cp(f"{GOLD}/a", f"{GOLD}/copy")
    assert not (out / "copy").exists()
    assert fs.cp(f"{GOLD}/a", f"{GOLD}/copy", recurse=True) is True
    assert (out / "copy" / "b" / "c.csv").read_bytes() == b"c"


def test_cp_of_a_missing_path_is_an_error(fs: Fs) -> None:
    with pytest.raises(FileSystemError, match="java.io.FileNotFoundException"):
        fs.cp(f"{GOLD}/missing.csv", f"{GOLD}/copy.csv")


# Contract: fs_file_onto_existing, checked on Databricks on 2026-12-25.
def test_cp_of_a_file_onto_an_existing_folder_puts_it_inside(fs: Fs, out: Path) -> None:
    (out / "folder").mkdir()
    assert fs.cp(f"{RAW}/orders.csv", f"{GOLD}/folder") is True
    assert (out / "folder" / "orders.csv").read_bytes() == b"store,qty\nnorth,2\n"


def test_cp_of_a_file_into_a_folder_replaces_a_file_of_that_name(fs: Fs, out: Path) -> None:
    make(out / "folder" / "orders.csv", b"old")
    assert fs.cp(f"{RAW}/orders.csv", f"{GOLD}/folder") is True
    assert (out / "folder" / "orders.csv").read_bytes() == b"store,qty\nnorth,2\n"


def test_cp_of_a_file_into_a_folder_holding_a_folder_of_that_name_is_an_error(
    fs: Fs, out: Path
) -> None:
    (out / "folder" / "orders.csv").mkdir(parents=True)
    with pytest.raises(FileSystemError, match="is a folder"):
        fs.cp(f"{RAW}/orders.csv", f"{GOLD}/folder")


def test_cp_of_a_file_into_a_folder_cannot_write_through_a_link_into_the_project(
    fs: Fs, out: Path, project: Path
) -> None:
    make(out / "orders.csv", b"changed")
    try:
        (out / "folder").mkdir()
        (out / "folder" / "orders.csv").symlink_to(project / "tests" / "data" / "orders.csv")
    except OSError:  # Windows may need extra permission to create one
        pytest.skip("this machine cannot create symbolic links")
    with pytest.raises(PathMappingError, match="project folder"):
        fs.cp(f"{GOLD}/orders.csv", f"{GOLD}/folder")
    assert (project / "tests" / "data" / "orders.csv").read_bytes() == b"store,qty\nnorth,2\n"


def test_cp_of_a_folder_into_itself_is_an_error(fs: Fs, out: Path) -> None:
    make(out / "a" / "b.csv")
    with pytest.raises(FileSystemError, match="into itself"):
        fs.cp(f"{GOLD}/a", f"{GOLD}/a/copy", recurse=True)


def test_cp_into_the_project_is_an_error(fs: Fs, out: Path) -> None:
    make(out / "a.csv")
    with pytest.raises(PathMappingError, match="project folder"):
        fs.cp(f"{GOLD}/a.csv", f"{RAW}/a.csv")


# mv


def test_mv_moves_a_file(fs: Fs, out: Path) -> None:
    make(out / "a.csv", b"a")
    assert fs.mv(f"{GOLD}/a.csv", f"{GOLD}/done/a.csv") is True
    assert not (out / "a.csv").exists()
    assert (out / "done" / "a.csv").read_bytes() == b"a"


def test_mv_moves_a_folder_only_with_recurse(fs: Fs, out: Path) -> None:
    make(out / "a" / "b.csv")
    with pytest.raises(FileSystemError, match="recurse=True"):
        fs.mv(f"{GOLD}/a", f"{GOLD}/moved")
    assert fs.mv(f"{GOLD}/a", f"{GOLD}/moved", recurse=True) is True
    assert (out / "moved" / "b.csv").exists()
    assert not (out / "a").exists()


def test_mv_of_a_missing_path_is_an_error(fs: Fs) -> None:
    with pytest.raises(FileSystemError, match="java.io.FileNotFoundException"):
        fs.mv(f"{GOLD}/missing.csv", f"{GOLD}/moved.csv")


# Contract: fs_file_onto_existing, checked on Databricks on 2026-12-25.
def test_mv_of_a_file_onto_an_existing_folder_puts_it_inside(fs: Fs, out: Path) -> None:
    make(out / "a.csv", b"a")
    (out / "folder").mkdir()
    assert fs.mv(f"{GOLD}/a.csv", f"{GOLD}/folder") is True
    assert (out / "folder" / "a.csv").read_bytes() == b"a"
    assert not (out / "a.csv").exists()


def test_mv_of_a_file_into_a_folder_holding_a_folder_of_that_name_is_an_error(
    fs: Fs, out: Path
) -> None:
    make(out / "a.csv")
    (out / "folder" / "a.csv").mkdir(parents=True)
    with pytest.raises(FileSystemError, match="is a folder"):
        fs.mv(f"{GOLD}/a.csv", f"{GOLD}/folder")
    assert (out / "a.csv").exists()


def test_mv_of_a_folder_into_itself_is_an_error(fs: Fs, out: Path) -> None:
    make(out / "a" / "b.csv")
    with pytest.raises(FileSystemError, match="into itself"):
        fs.mv(f"{GOLD}/a", f"{GOLD}/a/moved", recurse=True)


def test_mv_out_of_the_project_is_an_error(fs: Fs, project: Path) -> None:
    # Moving takes the file away, so the committed test data would change.
    with pytest.raises(PathMappingError, match="project folder"):
        fs.mv(f"{RAW}/orders.csv", f"{GOLD}/orders.csv")
    assert (project / "tests" / "data" / "orders.csv").exists()


# mount, unmount and everything else


@pytest.mark.parametrize("name", ["mount", "unmount"])
def test_mounting_is_an_error_that_suggests_a_path_mapping(fs: Fs, name: str) -> None:
    with pytest.raises(UnsupportedFeatureError) as caught:
        getattr(fs, name)("wasbs://raw@acct.blob.core.windows.net", "/mnt/raw")
    assert f"dbutils.fs.{name} is not supported" in str(caught.value)
    assert "paths=" in str(caught.value)


@pytest.mark.parametrize("name", ["mounts", "refreshMounts", "updateMount", "help"])
def test_other_fs_calls_are_unsupported(fs: Fs, name: str) -> None:
    with pytest.raises(UnsupportedFeatureError, match=f"dbutils.fs.{name} is not supported"):
        getattr(fs, name)


def test_file_system_error_can_be_caught_as_a_lakepreflight_error() -> None:
    assert issubclass(FileSystemError, LakePreflightError)


def test_import_does_not_load_pyspark() -> None:
    code = "import sys, lakepreflight.dbutils.fs; sys.exit('pyspark' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, (
        result.stderr or "importing lakepreflight.dbutils.fs loaded pyspark"
    )


def test_cp_into_a_folder_cannot_write_through_a_link_into_the_project(
    fs: Fs, out: Path, project: Path
) -> None:
    make(out / "new" / "link" / "orders.csv", b"changed")
    try:
        (out / "old").mkdir()
        (out / "old" / "link").symlink_to(project / "tests" / "data", target_is_directory=True)
    except OSError:  # Windows may need extra permission to create one
        pytest.skip("this machine cannot create symbolic links")
    with pytest.raises(PathMappingError, match="project folder"):
        fs.cp(f"{GOLD}/new", f"{GOLD}/old", recurse=True)
    assert (project / "tests" / "data" / "orders.csv").read_bytes() == b"store,qty\nnorth,2\n"
