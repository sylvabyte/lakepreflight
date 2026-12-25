"""Read Databricks notebooks that were exported as `.py` source files."""

import re
import warnings
from dataclasses import dataclass, field, replace
from pathlib import Path

from lakepreflight.errors import NotebookFormatError, UnsupportedFeatureError

HEADER = "# Databricks notebook source"
SEPARATOR = "# COMMAND ----------"
EXPORT_HINT = "Export the notebook from Databricks as a source file (.py)."

TITLE = "# DBTITLE "
MAGIC = "# MAGIC"
MARKDOWN = ("%md", "%md-sandbox")
INSTALL = ("%pip", "%restart_python")
MAGIC_FIXES = {
    "%run": "Move the shared code into a Python module and import it.",
    "%sh": "Use Python's subprocess module instead.",
    "%fs": "Use dbutils.fs instead.",
}
OTHER_MAGIC_FIX = "Rewrite the cell in Python or SQL."

# Anything left unclosed runs to the end, so that Spark reports the real mistake.
SQL_COMMENT_OR_QUOTE = re.compile(
    r"""
    (?P<comment>
        --[^\n]*
        | /\*(?:/\*.*?\*/|.)*?(?:\*/|(?P<unclosed>\Z))  # allows one comment inside another
    )
    | \b[rR](?:'[^']*(?:'|\Z) | "[^"]*(?:"|\Z))         # raw string: backslash is ordinary
    | '(?:\\.|[^'\\])*(?:'|\Z)
    | "(?:\\.|[^"\\])*(?:"|\Z)
    | `[^`]*(?:`|\Z)
    """,
    re.DOTALL | re.VERBOSE,
)
SQL_SCRIPT = re.compile(r"\s*(\w+\s*:\s*)?BEGIN\b", re.IGNORECASE)


@dataclass(frozen=True)
class Cell:
    source: str
    first_line: int  # position in the notebook file, counting from 1
    language: str = "python"  # or "sql"
    # False for a SQL statement that another statement of the same notebook cell follows.
    # Left out of comparisons: it only tells the runner where a notebook cell ends.
    ends_cell: bool = field(default=True, compare=False)


def read_source(path: Path) -> str:
    """Return the notebook's text, or raise if the file is not a notebook."""
    if path.suffix.lower() == ".ipynb":
        raise NotebookFormatError(
            f"{path} is a Jupyter notebook, which is not supported yet. {EXPORT_HINT}"
        )
    # "utf-8-sig" also drops the hidden marker (BOM) that some Windows editors add.
    try:
        source = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise NotebookFormatError(f"{path} is not saved as UTF-8. {EXPORT_HINT}") from error
    if source.split("\n", 1)[0] != HEADER:
        raise NotebookFormatError(
            f'{path} is not a Databricks notebook: line 1 must be "{HEADER}". {EXPORT_HINT}'
        )
    return source


def magic_text(line: str) -> str | None:
    """Return what follows `# MAGIC`, or None if the line is not part of a magic."""
    if line.rstrip() == MAGIC:
        return ""
    if line.startswith(MAGIC + " "):
        return line.removeprefix(MAGIC + " ")
    return None


def split_sql(path: Path, sql: str, first_line: int) -> list[Cell]:
    """Return one cell per statement, because Spark runs only one at a time."""

    # The same text at the same length, with comments blanked and quoted text hidden,
    # so that every `;` still visible really ends a statement.
    def hide(match: re.Match[str]) -> str:
        is_comment = match["comment"] and match["unclosed"] is None
        return (" " if is_comment else "x") * len(match[0])

    visible = SQL_COMMENT_OR_QUOTE.sub(hide, sql)
    cells: list[Cell] = []
    position = 0
    for part in visible.split(";"):
        start = position + len(part) - len(part.lstrip())
        end = position + len(part.rstrip())
        position += len(part) + 1
        if not part.strip():
            continue
        line = first_line + sql.count("\n", 0, start)
        if SQL_SCRIPT.match(part):
            raise UnsupportedFeatureError(
                f"{path}, line {line}: LakePreflight cannot run SQL scripts (BEGIN ... END) yet. "
                "For now, run the statements separately, or move the logic to Python."
            )
        cells.append(Cell(sql[start:end], line, "sql", ends_cell=False))
    if cells:
        cells[-1] = replace(cells[-1], ends_cell=True)
    return cells


def belongs_to_install(code: list[str], index: int) -> bool:
    """Say whether a line of a `%pip` cell can be skipped without losing any code."""
    text = code[index].strip()
    return (
        text == ""
        or text.startswith("#")
        or text.split()[0] in INSTALL
        or text == "dbutils.library.restartPython()"
        or (index > 0 and code[index - 1].rstrip().endswith("\\"))  # continues the line above
    )


def read_cell(path: Path, block: list[str], first_line: int) -> list[Cell]:
    """Turn the lines of one notebook cell into the cells to run, which may be none."""
    code = [magic_text(line) or "" for line in block]
    # Only the first command counts: later ones are text inside that magic.
    start = next((i for i, text in enumerate(code) if text.lstrip().startswith("%")), None)
    if start is None:
        return [Cell("\n".join(block).rstrip(), first_line)]

    command = code[start].split()[0]
    if command not in (*MARKDOWN, *INSTALL, "%python", "%sql"):
        fix = MAGIC_FIXES.get(command, OTHER_MAGIC_FIX)
        raise UnsupportedFeatureError(
            f"{path}, line {first_line + start}: {command} is not supported. {fix}"
        )
    for index, line in enumerate(block):
        is_code = line.strip() and magic_text(line) is None
        # Databricks runs the code that follows %pip in its cell, but not another magic.
        runs_after_pip = command == "%pip" and index > start and not code[index].startswith("%")
        belongs = belongs_to_install(code, index) or runs_after_pip
        if is_code or (command in INSTALL and not belongs):
            raise UnsupportedFeatureError(
                f"{path}, line {first_line + index}: this cell mixes {command} with ordinary "
                "code. Put them in separate cells."
            )
    if command in MARKDOWN:
        return []
    if command in INSTALL:
        # The command itself stays out of the message: it can contain a password.
        warnings.warn(
            f"{path}, line {first_line + start}: {command} was skipped. "
            "Install the packages this notebook needs in your test environment.",
            stacklevel=3,
        )
        # Blank out what belongs to installing, keeping each line, so line numbers stay right.
        skipped: list[bool] = []
        for index in range(len(code)):
            continues = index > 0 and code[index - 1].rstrip().endswith("\\")
            skipped.append(skipped[-1] if continues else belongs_to_install(code, index))
        kept = ("" if skip else text for skip, text in zip(skipped, code, strict=True))
        source = "\n".join(kept).rstrip()
        return [Cell(source, first_line)] if source.strip() else []
    # Blank out the command but keep its line, so that line numbers stay right.
    code[start] = code[start].strip().removeprefix(command).lstrip()
    source = "\n".join(code).rstrip()
    if command == "%sql":
        return split_sql(path, source, first_line)
    return [Cell(source, first_line)] if source else []


def read_cells(path: Path) -> list[Cell]:
    """Split the notebook into cells to run, with one cell per SQL statement."""
    cells: list[Cell] = []
    block: list[str] = []
    first_line = 0
    # Not splitlines(): it also splits on rare characters that Python keeps on one line.
    lines = read_source(path).split("\n")[1:]
    # The extra separator closes the last cell.
    for number, line in enumerate([*lines, SEPARATOR], start=2):
        if line.rstrip() == SEPARATOR:
            if block:
                cells.extend(read_cell(path, block, first_line))
            block = []
        elif block or (line.strip() and not line.startswith(TITLE)):
            if not block:
                first_line = number
            block.append(line)
    return cells
