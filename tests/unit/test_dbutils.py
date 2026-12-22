import copy
from pathlib import Path

import pytest

from lakepreflight.dbutils import DBUtils
from lakepreflight.dbutils.fs import Fs
from lakepreflight.errors import PathMappingError, UnsupportedFeatureError


@pytest.mark.parametrize("name", ["credentials", "data", "help", "jobs", "widgetz"])
def test_unsupported_part_is_an_error_that_says_what_to_do(name: str) -> None:
    with pytest.raises(UnsupportedFeatureError) as error:
        getattr(DBUtils(), name)
    assert f"dbutils.{name} is not supported" in str(error.value)
    assert "Databricks workspace" in str(error.value)


def test_unsupported_call_stops_at_the_first_unknown_name() -> None:
    with pytest.raises(UnsupportedFeatureError, match=r"dbutils\.jobs is not supported"):
        DBUtils().jobs.taskValues.set(key="rows", value=3)


def test_asking_whether_an_unsupported_part_exists_is_also_an_error() -> None:
    # Returning False would let a notebook skip the code without anyone noticing.
    with pytest.raises(UnsupportedFeatureError):
        hasattr(DBUtils(), "credentials")


def test_python_can_still_look_for_its_own_special_names() -> None:
    # Python and tools such as IPython probe objects for these and expect an ordinary "no".
    dbutils = DBUtils()
    assert not hasattr(dbutils, "__wrapped__")
    assert not hasattr(dbutils, "_repr_html_")
    assert isinstance(copy.copy(dbutils), DBUtils)


GOLD = "abfss://gold@acct.dfs.core.windows.net"


def test_fs_works_on_the_folders_the_test_maps(tmp_path: Path) -> None:
    project, out = tmp_path / "project", tmp_path / "out"
    project.mkdir()
    dbutils = DBUtils(paths={GOLD: out}, project=project)
    assert dbutils.fs.put(f"{GOLD}/notes.txt", "hello") is True
    assert [info.path for info in dbutils.fs.ls(GOLD)] == [f"{GOLD}/notes.txt"]
    assert dbutils.fs.head(f"{GOLD}/notes.txt") == "hello"
    assert (out / "notes.txt").read_bytes() == b"hello"


def test_fs_does_not_write_inside_the_project(tmp_path: Path) -> None:
    dbutils = DBUtils(paths={GOLD: tmp_path / "data"}, project=tmp_path)
    with pytest.raises(PathMappingError, match="project folder"):
        dbutils.fs.mkdirs(f"{GOLD}/sales")
    assert not (tmp_path / "data").exists()


def test_project_is_the_current_folder_unless_given(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "a.txt").write_bytes(b"from the project")
    dbutils = DBUtils(paths={GOLD: "data"})
    assert dbutils.fs.head(f"{GOLD}/a.txt") == "from the project"
    with pytest.raises(PathMappingError, match="project folder"):
        dbutils.fs.put(f"{GOLD}/b.txt", "x")


def test_fs_without_paths_says_to_map_them() -> None:
    fs = DBUtils().fs
    assert isinstance(fs, Fs)
    with pytest.raises(PathMappingError, match="paths="):
        fs.ls("dbfs:/orders")
