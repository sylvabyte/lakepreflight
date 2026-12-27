"""The stand-in for `dbutils.fs`, which works on the local folders that a test maps."""

import builtins
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from lakepreflight.dbutils.base import Part
from lakepreflight.errors import FileSystemError, UnsupportedFeatureError
from lakepreflight.paths import PathMap

# The argument names below, such as `maxBytes`, are the ones Databricks uses,
# except `from_`, because `from` is a Python keyword.


@dataclass(frozen=True)
class FileInfo:
    path: str  # as the notebook wrote it, so the notebook can use it again
    name: str  # folders end in "/", as on Databricks
    size: int
    modificationTime: int  # milliseconds since 1970


def child_path(folder: str, name: str) -> str:
    return folder + name if folder.endswith("/") else f"{folder}/{name}"


def file_info(path: str, local: Path) -> FileInfo:
    stat = local.stat()
    name = local.name
    size = stat.st_size
    if local.is_dir():
        path, name, size = path.rstrip("/") + "/", name + "/", 0
    return FileInfo(path, name, size, stat.st_mtime_ns // 1_000_000)


class Fs(Part):
    _path = "dbutils.fs"

    def __init__(self, paths: PathMap) -> None:
        self._paths = paths

    # `builtins.list`, because `list` alone could mean a method in this class.
    def ls(self, dir: str) -> builtins.list[FileInfo]:
        local = self._existing(dir)
        # Databricks lists /Volumes/... as dbfs:/Volumes/...; other paths come back as given.
        shown = "dbfs:" + dir if dir.startswith("/Volumes/") else dir
        if local.is_file():
            return [file_info(shown, local)]
        children = sorted(local.iterdir(), key=lambda child: child.name)
        return [file_info(child_path(shown, child.name), child) for child in children]

    def head(self, file: str, maxBytes: int = 65536) -> str:
        if not isinstance(maxBytes, int) or isinstance(maxBytes, bool) or maxBytes < 1:
            raise FileSystemError(
                f"dbutils.fs.head: maxBytes must be a whole number above 0, not {maxBytes!r}."
            )
        local = self._existing(file)
        if local.is_dir():
            raise FileSystemError(f"{file!r} is a folder. dbutils.fs.head reads only files.")
        with local.open("rb") as handle:
            data = handle.read(maxBytes)
        # A character cut in half at the end becomes a replacement mark instead of an error.
        return data.decode("utf-8", errors="replace")

    def put(self, file: str, contents: str, overwrite: bool = False) -> bool:
        if not isinstance(contents, str):
            raise FileSystemError(
                f"dbutils.fs.put: contents must be a string, not {type(contents).__name__}."
            )
        local = self._paths.local(file, write=True)
        if local.is_dir():
            raise FileSystemError(f"{file!r} is a folder, so dbutils.fs.put cannot write it.")
        if local.exists() and not overwrite:
            raise FileSystemError(f"{file!r} already exists. Pass overwrite=True to replace it.")
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(contents.encode())  # bytes, so Windows keeps the "\n" line endings
        return True

    def mkdirs(self, dir: str) -> bool:
        local = self._paths.local(dir, write=True)
        for folder in (local, *local.parents):
            if folder.is_file():
                raise FileSystemError(f"Cannot create {dir!r}: {folder} is a file.")
        local.mkdir(parents=True, exist_ok=True)
        return True

    def rm(self, dir: str, recurse: bool = False) -> bool:
        local = self._paths.local(dir, write=True)
        if not local.exists() and not local.is_symlink():
            return False  # Databricks returns False for a missing path instead of failing
        if local.is_dir() and not local.is_symlink():
            # Databricks removes an empty folder without recurse=True, but not a full one.
            if any(local.iterdir()):
                self._check_recurse("rm", dir, recurse)
            shutil.rmtree(local)
        else:
            local.unlink()
        return True

    def cp(self, from_: str, to: str, recurse: bool = False) -> bool:
        source, target = self._source_and_target("cp", from_, to, recurse)
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, copy_function=self._copy_file, dirs_exist_ok=True)
        else:
            shutil.copyfile(source, target)
        return True

    def _copy_file(self, source: str, target: str) -> None:
        # Checked file by file: the target folder may already hold a link into the project.
        shutil.copy2(source, self._paths.local(target, write=True))

    def mv(self, from_: str, to: str, recurse: bool = False) -> bool:
        # Moving takes the source away, so the source is checked as a write too.
        source, target = self._source_and_target("mv", from_, to, recurse, write_source=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(source, target)
        return True

    def mount(self, *args: object, **kwargs: object) -> NoReturn:
        self._no_mounts("mount")

    def unmount(self, *args: object, **kwargs: object) -> NoReturn:
        self._no_mounts("unmount")

    def _existing(self, path: str, *, write: bool = False) -> Path:
        local = self._paths.local(path, write=write)
        if not local.exists() and not local.is_symlink():
            # Notebooks often look for the Java name to tell a missing path from other errors.
            raise FileSystemError(f"{path!r} does not exist (java.io.FileNotFoundException).")
        return local

    def _source_and_target(
        self, name: str, from_: str, to: str, recurse: bool, *, write_source: bool = False
    ) -> tuple[Path, Path]:
        source = self._existing(from_, write=write_source)
        target = self._paths.local(to, write=True)
        if source.is_dir():
            self._check_recurse(name, from_, recurse)
            if target.resolve().is_relative_to(source.resolve()):
                raise FileSystemError(f"dbutils.fs.{name} cannot put {from_!r} into itself.")
        elif target.is_dir():
            # Databricks puts a file inside a folder that already exists. The new path is
            # checked again, because the folder may hold a link with the file's name.
            to = child_path(to, source.name)
            target = self._paths.local(to, write=True)
            if target.is_dir():
                raise FileSystemError(f"{to!r} is a folder, so dbutils.fs.{name} cannot write it.")
        return source, target

    @staticmethod
    def _check_recurse(name: str, path: str, recurse: bool) -> None:
        if not recurse:
            raise FileSystemError(
                f"{path!r} is a folder. Pass recurse=True to dbutils.fs.{name} it."
            )

    @staticmethod
    def _no_mounts(name: str) -> NoReturn:
        raise UnsupportedFeatureError(
            f"dbutils.fs.{name} is not supported. Instead of mounting storage, map its path "
            "to a local folder in the test, for example paths={'/mnt/raw': tmp_path / 'raw'}."
        )
