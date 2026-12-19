"""Read Databricks notebooks that were exported as `.py` source files."""

from dataclasses import dataclass
from pathlib import Path

from lakepreflight.errors import NotebookFormatError, UnsupportedFeatureError

HEADER = "# Databricks notebook source"
SEPARATOR = "# COMMAND ----------"
EXPORT_HINT = "Export the notebook from Databricks as a source file (.py)."

MAGIC = "# MAGIC"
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


def check_magic(path: Path, block: list[str], first_line: int) -> None:
    """Raise if the cell uses a magic command."""
    for number, line in enumerate(block, start=first_line):
        words = line.removeprefix(MAGIC + " ").split()
        if line.startswith(MAGIC + " ") and words and words[0].startswith("%"):
            command = words[0]
            fix = MAGIC_FIXES.get(command, OTHER_MAGIC_FIX)
            raise UnsupportedFeatureError(
                f"{path}, line {number}: {command} is not supported. {fix}"
            )


def read_cells(path: Path) -> list[Cell]:
    """Split the notebook into cells, leaving out blank ones."""
    cells: list[Cell] = []
    block: list[str] = []
    first_line = 0
    # Not splitlines(): it also splits on rare characters that Python keeps on one line.
    lines = read_source(path).split("\n")[1:]
    # The extra separator closes the last cell.
    for number, line in enumerate([*lines, SEPARATOR], start=2):
        if line.rstrip() == SEPARATOR:
            if block:
                check_magic(path, block, first_line)
                cells.append(Cell("\n".join(block).rstrip(), first_line))
            block = []
        elif block or line.strip():
            if not block:
                first_line = number
            block.append(line)
    return cells
