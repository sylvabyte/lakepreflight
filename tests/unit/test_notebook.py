from pathlib import Path

import pytest

from lakepreflight.errors import (
    LakePreflightError,
    NotebookFormatError,
    UnsupportedFeatureError,
)
from lakepreflight.notebook import Cell, read_cells, read_source

HEADER = "# Databricks notebook source\n"
SEPARATOR = "\n# COMMAND ----------\n\n"


def write(folder: Path, text: str, encoding: str = "utf-8") -> Path:
    path = folder / "orders.py"
    path.write_text(text, encoding=encoding)
    return path


def test_reads_a_notebook(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "total = 1\n")
    assert read_source(path) == HEADER + "total = 1\n"


def test_header_alone_is_a_valid_notebook(tmp_path: Path) -> None:
    assert read_source(write(tmp_path, HEADER)) == HEADER


def test_hidden_marker_from_windows_editors_is_ignored(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER, encoding="utf-8-sig")
    assert read_source(path) == HEADER


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty file"),
        pytest.param("total = 1\n", id="ordinary Python file"),
        pytest.param("\n" + HEADER, id="header on line 2"),
        pytest.param("# Databricks notebook source code\n", id="header with extra text"),
    ],
)
def test_missing_header_is_an_error(tmp_path: Path, text: str) -> None:
    path = write(tmp_path, text)
    with pytest.raises(NotebookFormatError) as caught:
        read_source(path)
    message = str(caught.value)
    assert str(path) in message
    assert "line 1" in message
    assert "# Databricks notebook source" in message


def test_format_error_can_be_caught_as_a_lakepreflight_error() -> None:
    assert issubclass(NotebookFormatError, LakePreflightError)


@pytest.mark.parametrize("name", ["orders.ipynb", "ORDERS.IPYNB"])
def test_jupyter_notebook_is_an_error_that_says_what_to_do(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_text('{"cells": []}', encoding="utf-8")
    with pytest.raises(NotebookFormatError, match="Jupyter notebook.*not supported") as caught:
        read_source(path)
    assert str(path) in str(caught.value)
    assert "source file (.py)" in str(caught.value)


def test_splits_cells_and_remembers_where_each_one_starts(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "a = 1\nb = 2\n" + SEPARATOR + "c = 3\n")
    assert read_cells(path) == [
        Cell(source="a = 1\nb = 2", first_line=2),
        Cell(source="c = 3", first_line=7),
    ]


def test_blank_lines_and_indentation_inside_a_cell_are_kept(tmp_path: Path) -> None:
    code = "def total():\n\n    return 1"
    assert read_cells(write(tmp_path, HEADER + code + "\n")) == [Cell(code, first_line=2)]


def test_blank_cells_are_dropped_without_shifting_line_numbers(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + SEPARATOR + "  \n" + SEPARATOR + "a = 1\n")
    assert read_cells(path) == [Cell("a = 1", first_line=9)]


def test_header_alone_has_no_cells(tmp_path: Path) -> None:
    assert read_cells(write(tmp_path, HEADER)) == []


def test_only_a_whole_separator_line_splits_cells(tmp_path: Path) -> None:
    code = 'a = "# COMMAND ----------"\n# COMMAND the fleet\nb = 2'
    assert read_cells(write(tmp_path, HEADER + code)) == [Cell(code, first_line=2)]


def test_reading_cells_also_needs_the_header(tmp_path: Path) -> None:
    with pytest.raises(NotebookFormatError):
        read_cells(write(tmp_path, "a = 1\n"))


# str.splitlines() treats these as line ends, but Python code does not.
@pytest.mark.parametrize("character", ["\x0c", "\x1c", "\x85", "\u2028"])
def test_line_numbers_agree_with_python(tmp_path: Path, character: str) -> None:
    text = HEADER + f"a = 1  # {character}\n" + SEPARATOR + "b = 2\nraise ValueError\n"
    path = write(tmp_path, text)
    cell = read_cells(path)[1]
    code = compile("\n" * (cell.first_line - 1) + cell.source, str(path), "exec")
    with pytest.raises(ValueError) as caught:
        exec(code)
    assert caught.traceback[-1].lineno + 1 == text.split("\n").index("raise ValueError") + 1


def test_windows_line_endings_give_the_same_cells(tmp_path: Path) -> None:
    text = HEADER + "a = 1\nb = 2\n" + SEPARATOR + "c = 3\n"
    unix, windows = tmp_path / "unix.py", tmp_path / "windows.py"
    # Bytes, because write_text() changes line endings on Windows.
    unix.write_bytes(text.encode())
    windows.write_bytes(text.replace("\n", "\r\n").encode())
    assert read_cells(windows) == read_cells(unix)
    assert [cell.first_line for cell in read_cells(windows)] == [2, 7]


def test_separators_without_code_give_no_cells(tmp_path: Path) -> None:
    assert read_cells(write(tmp_path, HEADER + SEPARATOR + SEPARATOR)) == []


def test_file_without_a_final_line_ending(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "a = 1\n" + SEPARATOR + "b = 2")
    assert read_cells(path) == [Cell("a = 1", first_line=2), Cell("b = 2", first_line=6)]


def test_text_in_any_language_is_kept(tmp_path: Path) -> None:
    code = 'city = "München नमस्ते 東京"'
    assert read_cells(write(tmp_path, HEADER + code)) == [Cell(code, first_line=2)]


@pytest.mark.parametrize("encoding", ["utf-16", "cp1252"])
def test_file_that_is_not_utf8_is_an_error(tmp_path: Path, encoding: str) -> None:
    path = write(tmp_path, HEADER + 'city = "München"\n', encoding=encoding)
    with pytest.raises(NotebookFormatError, match="not saved as UTF-8") as caught:
        read_cells(path)
    assert str(path) in str(caught.value)


@pytest.mark.parametrize(
    ("command", "fix"),
    [
        ("%run ./shared", "import it"),
        ("%sh ls /tmp", "subprocess"),
        ("%fs ls /tmp", "dbutils.fs"),
        ("%scala val a = 1", "Python or SQL"),
        ("%r a <- 1", "Python or SQL"),
        ("%unknown", "Python or SQL"),
        ("% ", "Python or SQL"),
    ],
)
def test_unsupported_magic_is_an_error_that_says_what_to_do(
    tmp_path: Path, command: str, fix: str
) -> None:
    path = write(tmp_path, HEADER + "a = 1\n" + SEPARATOR + f"# MAGIC {command}\n")
    with pytest.raises(UnsupportedFeatureError) as caught:
        read_cells(path)
    message = str(caught.value)
    assert message.startswith(f"{path}, line 6: {command.split()[0]} is not supported.")
    assert fix in message


def test_unsupported_magic_error_gives_the_line_of_the_magic(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "# DBTITLE 1,List files\n# MAGIC\n# MAGIC %sh\n# MAGIC ls\n")
    with pytest.raises(UnsupportedFeatureError, match="line 4: %sh is"):
        read_cells(path)


def test_unsupported_error_can_be_caught_as_a_lakepreflight_error() -> None:
    assert issubclass(UnsupportedFeatureError, LakePreflightError)


def test_code_that_only_looks_like_a_magic_is_kept(tmp_path: Path) -> None:
    code = "# MAGICAL %sh\na = '# MAGIC %sh'\nb = 7 %a"
    assert read_cells(write(tmp_path, HEADER + code)) == [Cell(code, first_line=2)]


@pytest.mark.parametrize("command", ["%md", "%md-sandbox"])
def test_markdown_cells_are_dropped(tmp_path: Path, command: str) -> None:
    text = f"# MAGIC {command}\n# MAGIC # Daily sales\n\n# MAGIC %sh is only text here\n"
    path = write(tmp_path, HEADER + text + SEPARATOR + "a = 1\n")
    assert read_cells(path) == [Cell("a = 1", first_line=9)]


def test_markdown_on_the_same_line_as_the_magic_is_dropped(tmp_path: Path) -> None:
    assert read_cells(write(tmp_path, HEADER + "# MAGIC %md # Daily sales\n")) == []


def test_titles_are_dropped_without_shifting_line_numbers(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "# DBTITLE 1,Load orders\na = 1\n")
    assert read_cells(path) == [Cell("a = 1", first_line=3)]


def test_title_above_a_magic_is_not_mixed_code(tmp_path: Path) -> None:
    text = "# DBTITLE 1,Notes\n# MAGIC %md\n# MAGIC Some notes\n"
    assert read_cells(write(tmp_path, HEADER + text)) == []


def test_title_alone_gives_no_cell(tmp_path: Path) -> None:
    assert read_cells(write(tmp_path, HEADER + "# DBTITLE 1,Nothing here\n")) == []


def test_python_magic_is_unwrapped_with_its_indentation(tmp_path: Path) -> None:
    text = "# MAGIC %python\n# MAGIC def total():\n# MAGIC\n# MAGIC     return 1\n"
    # The magic's own line stays as a blank one, so later lines keep their numbers.
    expected = Cell("\ndef total():\n\n    return 1", first_line=2)
    assert read_cells(write(tmp_path, HEADER + text)) == [expected]


def test_python_on_the_same_line_as_the_magic_is_kept(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "# MAGIC %python a = 1\n# MAGIC b = 2\n")
    assert read_cells(path) == [Cell("a = 1\nb = 2", first_line=2)]


def test_python_magic_without_code_gives_no_cell(tmp_path: Path) -> None:
    assert read_cells(write(tmp_path, HEADER + "# MAGIC %python\n")) == []


def test_errors_inside_a_python_magic_point_at_the_notebook_line(tmp_path: Path) -> None:
    text = (
        HEADER
        + "a = 1\n"
        + SEPARATOR
        + "# MAGIC %python\n# MAGIC b = 2\n# MAGIC raise ValueError\n"
    )
    path = write(tmp_path, text)
    cell = read_cells(path)[1]
    code = compile("\n" * (cell.first_line - 1) + cell.source, str(path), "exec")
    with pytest.raises(ValueError) as caught:
        exec(code)
    assert caught.traceback[-1].lineno + 1 == 8


@pytest.mark.parametrize("command", ["%md", "%python"])
def test_mixing_a_magic_with_ordinary_code_is_an_error(tmp_path: Path, command: str) -> None:
    path = write(tmp_path, HEADER + f"# MAGIC {command}\n# MAGIC a\nb = 2\n")
    with pytest.raises(UnsupportedFeatureError) as caught:
        read_cells(path)
    message = str(caught.value)
    assert message.startswith(f"{path}, line 4: ")
    assert f"mixes {command} with ordinary code" in message
    assert "separate cells" in message


def sql_cells(folder: Path, sql: str) -> list[Cell]:
    """Read a notebook with one `%sql` cell, whose SQL starts on line 3."""
    lines = ["# MAGIC %sql", *(f"# MAGIC {line}" for line in sql.split("\n"))]
    return read_cells(write(folder, HEADER + "\n".join(lines) + "\n"))


def test_only_the_last_statement_of_a_sql_cell_ends_it(tmp_path: Path) -> None:
    text = (
        HEADER
        + "# MAGIC %sql\n# MAGIC SELECT 1;\n# MAGIC SELECT 2"
        + SEPARATOR
        + "# MAGIC %sql\n# MAGIC SELECT 3"
        + SEPARATOR
        + "a = 1\n"
    )
    cells = read_cells(write(tmp_path, text))
    assert [(cell.source, cell.ends_cell) for cell in cells] == [
        ("SELECT 1", False),
        ("SELECT 2", True),
        ("SELECT 3", True),
        ("a = 1", True),
    ]


def test_cells_are_python_unless_they_say_otherwise(tmp_path: Path) -> None:
    assert read_cells(write(tmp_path, HEADER + "a = 1"))[0].language == "python"


def test_sql_magic_is_unwrapped(tmp_path: Path) -> None:
    sql = "SELECT store,\n  qty\n\nFROM orders"
    assert sql_cells(tmp_path, sql) == [Cell(sql, first_line=3, language="sql")]


def test_sql_on_the_same_line_as_the_magic_is_kept(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "# MAGIC %sql SELECT 1\n")
    assert read_cells(path) == [Cell("SELECT 1", first_line=2, language="sql")]


def test_each_sql_statement_becomes_a_cell_with_its_own_line(tmp_path: Path) -> None:
    assert sql_cells(tmp_path, "SELECT 1; SELECT 2;\n\n-- the last one\nSELECT\n  3;\n") == [
        Cell("SELECT 1", first_line=3, language="sql"),
        Cell("SELECT 2", first_line=3, language="sql"),
        Cell("SELECT\n  3", first_line=6, language="sql"),
    ]


@pytest.mark.parametrize(
    "sql",
    [
        pytest.param("SELECT 'a;b'", id="single quotes"),
        pytest.param('SELECT "a;b"', id="double quotes"),
        pytest.param("SELECT 1 AS `a;b`", id="backticks"),
        pytest.param(r"SELECT 'it\'s;'", id="escaped quote"),
        pytest.param("SELECT 'it''s;'", id="doubled quote"),
        pytest.param(r"SELECT r'C:\', ';'", id="raw string ending in a backslash"),
        pytest.param("SELECT 'a\n;\nb'", id="string over several lines"),
        pytest.param("SELECT '--', ';'", id="comment marker in a string"),
        pytest.param("SELECT 1 -- a;b's\n+ 1", id="line comment"),
        pytest.param("SELECT /* a;b's\n; */ 1", id="block comment"),
        pytest.param("SELECT /* a /* b */ ; */ 1", id="nested block comment"),
        pytest.param("SELECT 'never closed; SELECT 2", id="unclosed quote"),
    ],
)
def test_semicolons_in_quotes_and_comments_do_not_split(tmp_path: Path, sql: str) -> None:
    assert sql_cells(tmp_path, sql) == [Cell(sql, first_line=3, language="sql")]


@pytest.mark.parametrize("sql", ["", ";;", "-- SELECT 1;", "/* SELECT 1; */ ;"])
def test_sql_with_nothing_to_run_gives_no_cell(tmp_path: Path, sql: str) -> None:
    assert sql_cells(tmp_path, sql) == []


@pytest.mark.parametrize("begin", ["BEGIN", "begin", "BEGIN ATOMIC", "totals: BEGIN"])
def test_sql_script_is_an_error_that_says_what_to_do(tmp_path: Path, begin: str) -> None:
    with pytest.raises(UnsupportedFeatureError) as caught:
        sql_cells(tmp_path, f"SELECT 1;\n-- a script\n{begin}\n  SELECT 2;\nEND")
    message = str(caught.value)
    assert message.startswith(f"{tmp_path / 'orders.py'}, line 5: ")
    assert "LakePreflight cannot run SQL scripts (BEGIN ... END) yet" in message
    assert "separately" in message


@pytest.mark.parametrize(
    "sql",
    ["SELECT CASE WHEN qty > 1 THEN 1 END FROM orders", "SELECT 1 AS begin", "-- BEGIN\nSELECT 1"],
)
def test_ordinary_sql_is_not_mistaken_for_a_script(tmp_path: Path, sql: str) -> None:
    assert len(sql_cells(tmp_path, sql)) == 1


def test_mixing_sql_with_ordinary_code_is_an_error(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "# MAGIC %sql\n# MAGIC SELECT 1\nb = 2\n")
    with pytest.raises(UnsupportedFeatureError, match="line 4: this cell mixes %sql"):
        read_cells(path)


@pytest.mark.parametrize("command", ["%pip install demo-package", "%restart_python"])
def test_install_cells_are_skipped_with_a_warning(tmp_path: Path, command: str) -> None:
    text = f"# DBTITLE 1,Setup\n# MAGIC {command}\n" + SEPARATOR + "a = 1\n"
    path = write(tmp_path, HEADER + text)
    with pytest.warns(UserWarning) as caught:
        cells = read_cells(path)
    assert cells == [Cell("a = 1", first_line=7)]
    (warning,) = caught
    message = str(warning.message)
    assert message.startswith(f"{path}, line 3: {command.split()[0]} was skipped.")
    assert "test environment" in message
    assert warning.filename == __file__  # the caller, not a line inside LakePreflight


def test_install_warning_does_not_repeat_the_command(tmp_path: Path) -> None:
    # A private package index can have a password in its address.
    command = "%pip install --index-url https://user:hunter2@example.com/simple demo-package"
    with pytest.warns(UserWarning, match="%pip was skipped") as caught:
        read_cells(write(tmp_path, HEADER + f"# MAGIC {command}\n"))
    assert "hunter2" not in str(caught[0].message)


def test_install_cell_may_hold_everything_that_belongs_to_installing(tmp_path: Path) -> None:
    lines = [
        "%pip install first-package \\",
        "  second-package",
        "# one more",
        "",
        "%pip install third-package",
        "%restart_python",
    ]
    text = "".join(f"# MAGIC {line}\n" for line in lines)
    with pytest.warns(UserWarning) as caught:
        assert read_cells(write(tmp_path, HEADER + text)) == []
    assert len(caught) == 1


# Contract: pip_variables_set_after_restart, checked on Databricks on 2026-12-26. It
# restarts Python there, so it must run here too and not be skipped with the install.
def test_restart_python_after_pip_in_the_same_cell_is_kept_as_python(tmp_path: Path) -> None:
    lines = ["%pip install demo-package", "dbutils.library.restartPython()"]
    path = write(tmp_path, HEADER + "".join(f"# MAGIC {line}\n" for line in lines))
    with pytest.warns(UserWarning, match="line 2: %pip was skipped"):
        cells = read_cells(path)
    assert cells == [Cell("\ndbutils.library.restartPython()", first_line=2)]


# Contract: pip_code_after_install, checked on Databricks on 2026-12-25. Code exported as
# `# MAGIC` lines after %pip runs there. A plain line or another magic was not checked.
def test_code_after_pip_in_the_same_cell_is_kept_as_python(tmp_path: Path) -> None:
    lines = [
        "%pip install demo-package \\",
        "  other-package",
        "import json",
        "value = 1 + \\",
        "  2",
    ]
    path = write(tmp_path, HEADER + "".join(f"# MAGIC {line}\n" for line in lines))
    with pytest.warns(UserWarning, match="line 2: %pip was skipped") as caught:
        cells = read_cells(path)
    assert cells == [Cell("\n\nimport json\nvalue = 1 + \\\n  2", first_line=2)]
    assert len(caught) == 1


@pytest.mark.parametrize("line", ["import demo", "# MAGIC %sh ls"])
def test_other_code_in_an_install_cell_is_not_lost(tmp_path: Path, line: str) -> None:
    path = write(tmp_path, HEADER + f"# MAGIC %pip install demo-package\n{line}\n")
    with pytest.raises(UnsupportedFeatureError, match="line 3: this cell mixes %pip"):
        read_cells(path)


def test_code_before_pip_in_the_same_cell_is_an_error(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "# MAGIC value = 1\n# MAGIC %pip install demo-package\n")
    with pytest.raises(UnsupportedFeatureError, match="line 2: this cell mixes %pip"):
        read_cells(path)


def test_code_after_restart_python_magic_is_an_error(tmp_path: Path) -> None:
    path = write(tmp_path, HEADER + "# MAGIC %restart_python\n# MAGIC value = 1\n")
    with pytest.raises(UnsupportedFeatureError, match="line 3: this cell mixes %restart_python"):
        read_cells(path)


def test_unclosed_sql_comment_is_kept_for_spark_to_report(tmp_path: Path) -> None:
    assert sql_cells(tmp_path, "SELECT 1;\nSELECT 2 /* never closed; SELECT 3") == [
        Cell("SELECT 1", first_line=3, language="sql"),
        Cell("SELECT 2 /* never closed; SELECT 3", first_line=4, language="sql"),
    ]
    assert len(sql_cells(tmp_path, "/* SELECT 1")) == 1
