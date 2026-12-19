"""Read Databricks notebooks that were exported as `.py` source files."""

from dataclasses import dataclass
from pathlib import Path

from lakepreflight.errors import NotebookFormatError, UnsupportedFeatureError

HEADER = "# Databricks notebook source"
SEPARATOR = "# COMMAND ----------"
EXPORT_HINT = "Export the notebook from Databricks as a source file (.py)."

TITLE = "# DBTITLE "
MAGIC = "# MAGIC"
MARKDOWN = ("%md", "%md-sandbox")
MAGIC_FIXES = {
    "%run": "Move the shared code into a Python module and import it.",
    "%sh": "Use Python's subprocess module instead.",
    "%fs": "Use dbutils.fs instead.",
}
OTHER_MAGIC_FIX = "Rewrite the cell in Python or SQL."


@dataclass(frozen=True)
class Cell:
    source: str
    first_line: int  # position in the notebook file, counting from 1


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


def read_cell(path: Path, block: list[str], first_line: int) -> Cell | None:
    """Turn the lines of one cell into a `Cell`, or None if it has nothing to run."""
    code = [magic_text(line) or "" for line in block]
    # Only the first command counts: later ones are text inside that magic.
    start = next((i for i, text in enumerate(code) if text.lstrip().startswith("%")), None)
    if start is None:
        return Cell("\n".join(block).rstrip(), first_line)

    command = code[start].split()[0]
    if command not in (*MARKDOWN, "%python"):
        fix = MAGIC_FIXES.get(command, OTHER_MAGIC_FIX)
        raise UnsupportedFeatureError(
            f"{path}, line {first_line + start}: {command} is not supported. {fix}"
        )
    for number, line in enumerate(block, start=first_line):
        if line.strip() and magic_text(line) is None:
            raise UnsupportedFeatureError(
                f"{path}, line {number}: this cell mixes {command} with ordinary code. "
                "Put them in separate cells."
            )
    if command in MARKDOWN:
        return None
    # Blank out the command but keep its line, so that line numbers stay right.
    code[start] = code[start].strip().removeprefix(command).lstrip()
    source = "\n".join(code).rstrip()
    return Cell(source, first_line) if source else None


def read_cells(path: Path) -> list[Cell]:
    """Split the notebook into cells, leaving out those with nothing to run."""
    cells: list[Cell] = []
    block: list[str] = []
    first_line = 0
    # Not splitlines(): it also splits on rare characters that Python keeps on one line.
    lines = read_source(path).split("\n")[1:]
    # The extra separator closes the last cell.
    for number, line in enumerate([*lines, SEPARATOR], start=2):
        if line.rstrip() == SEPARATOR:
            if block:
                cell = read_cell(path, block, first_line)
                if cell:
                    cells.append(cell)
            block = []
        elif block or (line.strip() and not line.startswith(TITLE)):
            if not block:
                first_line = number
            block.append(line)
    return cells
