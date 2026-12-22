"""Turn the cloud paths a notebook uses into local paths that a test chooses."""

import os
import re
from collections.abc import Mapping
from pathlib import Path

from lakepreflight.errors import PathMappingError

SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")  # such as abfss:// or s3://
CLOUD_ROOTS = ("dbfs:", "/Volumes", "/mnt")
SAFE_PLACE = "Map it to a folder under tmp_path instead"


def clean(path: str) -> str:
    """Drop repeated and trailing slashes, which do not change where a path points."""
    scheme = SCHEME.match(path)
    start = scheme.end() if scheme else 0
    return path[:start] + re.sub("/{2,}", "/", path[start:]).rstrip("/")


def is_cloud(path: str) -> bool:
    return bool(SCHEME.match(path)) or any(
        path == root or path.startswith(root + "/") for root in CLOUD_ROOTS
    )


def is_inside(path: Path, folder: Path) -> bool:
    return path.is_relative_to(folder)


class PathMap:
    """Local paths for the paths a notebook uses, with the rules that keep test data safe.

    `project` is the user's repository. Nothing may be written inside it, because it holds
    committed test data. Relative local paths are relative to it.
    """

    def __init__(
        self, paths: Mapping[str, str | os.PathLike[str]], *, project: str | os.PathLike[str]
    ) -> None:
        self._project = Path(project).resolve()
        self._targets: dict[str, Path] = {}
        for key, target in paths.items():
            if not isinstance(key, str) or not clean(key):
                raise PathMappingError(
                    f"Mapping key {key!r} must be a path that the notebook uses, "
                    "such as 'abfss://raw@myaccount.dfs.core.windows.net/orders'."
                )
            self._targets[clean(key)] = (self._project / target).resolve()

    def local(self, path: str | os.PathLike[str], *, write: bool = False) -> Path:
        """Return where `path` is on this machine, or raise if the notebook may not use it."""
        text = os.fspath(path)
        found = self._find(text)
        if write:
            self._check_write(text, found)
        return found

    def _find(self, text: str) -> Path:
        if text.startswith("file:"):
            name = text.removeprefix("file:")
            if name.startswith("//"):  # file:///tmp/a is the same as file:/tmp/a
                name = "/" + name.lstrip("/")
            return (self._project / name).resolve()

        path = clean(text)
        if not SCHEME.match(path) and not path.startswith("dbfs:"):
            # A path that is already inside a mapped folder stays as it is. This also keeps
            # a project under /mnt/c/ on WSL2 from being taken for a Databricks mount.
            local = (self._project / text).resolve()
            if any(is_inside(local, target) for target in self._targets.values()):
                return local

        for key in sorted(self._targets, key=len, reverse=True):
            prefix = key if key.endswith("/") else key + "/"
            if path == key or path.startswith(prefix):
                rest = path[len(key) :].strip("/")
                parts = rest.split("/") if rest else []
                if ".." in parts:
                    raise PathMappingError(
                        f"{text!r} contains '..', which could reach files outside the folder "
                        "it is mapped to. Write the path without it."
                    )
                return self._targets[key].joinpath(*parts)

        if is_cloud(path):
            raise PathMappingError(
                f"{text!r} is not mapped to a local path. Map it in the test, "
                f"for example paths={{{text!r}: tmp_path / 'data'}}."
            )
        return (self._project / text).resolve()

    def _check_write(self, text: str, found: Path) -> None:
        real = found.resolve()  # follows symbolic links, so none can lead into the project
        if is_inside(real, self._project):
            raise PathMappingError(
                f"{text!r} would be written inside the project folder {self._project}, "
                f"which holds committed test data. {SAFE_PLACE}."
            )
        if not any(is_inside(real, target) for target in self._targets.values()):
            raise PathMappingError(
                f"{text!r}: a notebook may write only inside a mapped folder. {SAFE_PLACE}, "
                f"for example paths={{{text!r}: tmp_path / 'out'}}."
            )
