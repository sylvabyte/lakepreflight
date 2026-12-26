"""Turn the cloud paths a notebook uses into local paths that a test chooses."""

import functools
import os
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NoReturn

from lakepreflight.errors import PathMappingError, SessionError, UnsupportedFeatureError
from lakepreflight.notebook import SQL_COMMENT_OR_QUOTE

SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")  # such as abfss:// or s3://
CLOUD_ROOTS = ("dbfs:", "/Volumes", "/mnt")
SAFE_PLACE = "Map it to a folder under tmp_path instead"


def clean(path: str) -> str:
    """Drop repeated and trailing slashes, which do not change where a path points."""
    scheme = SCHEME.match(path)
    start = scheme.end() if scheme else 0
    return path[:start] + re.sub("/{2,}", "/", path[start:]).rstrip("/")


def spellings(path: str) -> tuple[str, ...]:
    """Return the ways of writing `path`: Databricks takes dbfs:/Volumes/... as /Volumes/..."""
    if path.startswith("dbfs:/Volumes/"):
        return path, path.removeprefix("dbfs:")
    if path.startswith("/Volumes/"):
        return path, "dbfs:" + path
    return (path,)


def is_cloud(path: str) -> bool:
    return bool(SCHEME.match(path)) or any(
        path == root or path.startswith(root + "/") for root in CLOUD_ROOTS
    )


def is_inside(path: Path, folder: Path) -> bool:
    return path.is_relative_to(folder)


class PathMap:
    """Local paths for the paths a notebook uses, with the rules that keep test data safe.

    `project` is the user's repository. Nothing may be written inside it, because it holds
    committed test data. Relative paths in the test's mapping are relative to it. A relative
    path in the notebook must be mapped, as it never means a local file on Databricks.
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
        local_path = not SCHEME.match(path) and not path.startswith("dbfs:")
        # Path.is_absolute() also accepts C:\... on Windows, where redirected paths look so.
        relative = local_path and not text.startswith("/") and not Path(text).is_absolute()
        if local_path and not relative:
            # A path that is already inside a mapped folder stays as it is. This also keeps
            # a project under /mnt/c/ on WSL2 from being taken for a Databricks mount.
            local = (self._project / text).resolve()
            if any(is_inside(local, target) for target in self._targets.values()):
                return local

        for key in sorted(self._targets, key=len, reverse=True):
            prefix = key if key.endswith("/") else key + "/"
            for spelling in spellings(path):
                if spelling == key or spelling.startswith(prefix):
                    rest = spelling[len(key) :].strip("/")
                    parts = rest.split("/") if rest else []
                    if ".." in parts:
                        raise PathMappingError(
                            f"{text!r} contains '..', which could reach files outside the "
                            "folder it is mapped to. Write the path without it."
                        )
                    return self._targets[key].joinpath(*parts)

        if is_cloud(path):
            raise PathMappingError(
                f"{text!r} is not mapped to a local path. Map it in the test, "
                f"for example paths={{{text!r}: tmp_path / 'data'}}."
            )
        if path.startswith("/"):
            raise PathMappingError(
                f"{text!r} has no scheme, so on Databricks it means a path in the DBFS root, "
                "not a file on this computer. Map it in the test, "
                f"for example paths={{{text!r}: tmp_path / 'data'}}."
            )
        if relative:
            raise PathMappingError(
                f"{text!r} is a relative path. On Databricks, dbutils.fs takes it as a path in "
                "the DBFS root and spark.read refuses it, so it never means a file next to the "
                f"notebook. Map it in the test, for example paths={{{text!r}: tmp_path / 'data'}}."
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


# The reader and writer methods that take paths. Their signatures are the same in
# PySpark 3.5, 4.0 and 4.1.
FORMATS = ("csv", "json", "orc", "parquet", "text")
READERS = (*FORMATS, "load")
WRITERS = (*FORMATS, "save")
STREAM_READERS = (*FORMATS, "load", "table")
STREAM_WRITERS = ("start", "toTable")
_MISSING = object()
_redirecting = False

Method = Callable[..., Any]


def map_value(paths: PathMap, value: object, write: bool) -> object:
    """Map one path or a list of paths. Anything else, such as None, stays as it is."""
    if isinstance(value, (str, os.PathLike)):
        return str(paths.local(value, write=write))
    if (
        isinstance(value, (list, tuple))
        and value
        and all(isinstance(item, (str, os.PathLike)) for item in value)
    ):
        return [str(paths.local(item, write=write)) for item in value]
    return value


def mapping_paths(original: Method, paths: PathMap, *, write: bool, every_argument: bool) -> Method:
    """Wrap a method whose first argument is a path, or whose every argument is."""

    @functools.wraps(original)
    def method(self: object, *args: object, **kwargs: object) -> Any:
        if every_argument:  # reader.parquet(a, b)
            args = tuple(map_value(paths, arg, write) for arg in args)
        elif args:  # later arguments, such as mode, are not paths
            args = (map_value(paths, args[0], write), *args[1:])
        for key in ("path", "paths"):
            if key in kwargs:
                kwargs[key] = map_value(paths, kwargs[key], write)
        return original(self, *args, **kwargs)

    return method


def mapping_option(original: Method, paths: PathMap, *, write: bool) -> Method:
    """Wrap `option(key, value)`, which can also give the path."""

    @functools.wraps(original)
    def method(self: object, key: object, value: object) -> Any:
        if isinstance(key, str) and key.lower() == "path":
            value = map_value(paths, value, write)
        return original(self, key, value)

    return method


def mapping_options(original: Method, paths: PathMap, *, write: bool) -> Method:
    """Wrap `options(**options)`, which can also give the path."""

    @functools.wraps(original)
    def method(self: object, **options: object) -> Any:
        mapped = {
            key: map_value(paths, value, write) if key.lower() == "path" else value
            for key, value in options.items()
        }
        return original(self, **mapped)

    return method


def checking_sql(original: Method) -> Method:
    """Wrap `spark.sql`, so that SQL from Python cells and from %sql cells is checked."""

    @functools.wraps(original)
    def method(self: object, *args: object, **kwargs: object) -> Any:
        query = args[0] if args else kwargs.get("sqlQuery")
        if isinstance(query, str):
            check_sql_paths(query)
        return original(self, *args, **kwargs)

    return method


def refusing_stream(name: str) -> Method:
    def method(self: object, *args: object, **kwargs: object) -> NoReturn:
        raise UnsupportedFeatureError(
            f"Streaming is not supported: {name} needs a Databricks workspace. Test the same "
            "logic as a batch job with spark.read and df.write instead."
        )

    return method


@contextmanager
def redirect_paths(paths: PathMap) -> Iterator[None]:
    """Send every path given to Spark's readers and writers through `paths`, and refuse
    paths written inside SQL text and streaming, which cannot be redirected.

    The patch changes Spark's classes for the whole process, so only one notebook can run
    at a time. The original methods are always put back, even after an error.
    """
    global _redirecting
    if _redirecting:
        raise SessionError(
            "Paths are already being redirected for another notebook run. "
            "LakePreflight runs one notebook at a time."
        )
    # Imported here, so that importing LakePreflight does not load PySpark.
    from pyspark.sql.readwriter import DataFrameReader, DataFrameWriter
    from pyspark.sql.session import SparkSession
    from pyspark.sql.streaming.readwriter import DataStreamReader, DataStreamWriter

    new: list[tuple[type, str, Method]] = []
    for cls, names, write in ((DataFrameReader, READERS, False), (DataFrameWriter, WRITERS, True)):
        for name in names:
            every = cls is DataFrameReader and name == "parquet"
            new.append(
                (
                    cls,
                    name,
                    mapping_paths(getattr(cls, name), paths, write=write, every_argument=every),
                )
            )
        new.append((cls, "option", mapping_option(cls.option, paths, write=write)))
        new.append((cls, "options", mapping_options(cls.options, paths, write=write)))
    new += [
        (DataStreamReader, name, refusing_stream(f"spark.readStream.{name}"))
        for name in STREAM_READERS
    ]
    new += [
        (DataStreamWriter, name, refusing_stream(f"writeStream.{name}")) for name in STREAM_WRITERS
    ]
    # Sessions made with spark.newSession() share this class, so they are checked too.
    new.append((SparkSession, "sql", checking_sql(SparkSession.sql)))

    saved = [(owner, name, owner.__dict__.get(name, _MISSING)) for owner, name, _ in new]
    _redirecting = True
    try:
        for owner, name, method in new:
            setattr(owner, name, method)
        yield
    finally:
        for owner, name, original in saved:
            if original is _MISSING:
                delattr(owner, name)
            else:
                setattr(owner, name, original)
        _redirecting = False


# SQL that reads or writes a path itself, which the reader/writer patch cannot see:
# a path in backticks after a file format, such as csv.`abfss://...`, and a quoted path
# after the words below. Only the end of the text before each quote is searched,
# so that long SQL stays fast.
SQL_FILE_FORMAT = re.compile(
    r"\b(?:csv|json|parquet|orc|text|delta|avro|binaryFile|xml)\s*\.\s*$", re.IGNORECASE
)
SQL_PATH_KEYWORD = re.compile(
    r"""
    (?: \b(?:LOCATION|INPATH|DIRECTORY)
      | \b(?:read_files|cloud_files)\s*\(
      | \bCOPY\s+INTO\b[^;]*?\bFROM
      | \bOPTIONS\s*\([^)]*\bpath\s*=?       # OPTIONS (path '...')
    )\s*$
    """,
    re.IGNORECASE | re.VERBOSE,
)
LOOK_BACK = 1000


def check_sql_paths(sql: str) -> None:
    """Raise if the SQL reads or writes a path, because such a path cannot be redirected."""

    def hide(match: re.Match[str]) -> str:
        return (" " if match["comment"] else "x") * len(match[0])

    visible = SQL_COMMENT_OR_QUOTE.sub(hide, sql)  # comments blanked and quoted text hidden
    for match in SQL_COMMENT_OR_QUOTE.finditer(sql):
        if match["comment"]:
            continue
        before = visible[max(0, match.start() - LOOK_BACK) : match.start()]
        token = match[0]
        rule = SQL_FILE_FORMAT if token.startswith("`") else SQL_PATH_KEYWORD
        if rule.search(before):
            token = token[1:] if token[0] in "rR" else token  # a raw string, r'...'
            path = token[1:-1] if len(token) > 1 and token[-1] == token[0] else token[1:]
            raise UnsupportedFeatureError(
                f"SQL uses the path {path!r}, which LakePreflight cannot redirect. Read it "
                f"with spark.read into a temp view first, for example spark.read.parquet("
                f"{path!r}).createOrReplaceTempView('data'), or write it with df.write, "
                "so that the path is mapped."
            )
