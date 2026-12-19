"""Read Databricks notebooks that were exported as `.py` source files."""

from dataclasses import dataclass
from pathlib import Path

from lakepreflight.errors import NotebookFormatError

HEADER = "# Databricks notebook source"
SEPARATOR = "# COMMAND ----------"
EXPORT_HINT = "Export the notebook from Databricks as a source file (.py)."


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
                cells.append(Cell("\n".join(block).rstrip(), first_line))
            block = []
        elif block or line.strip():
            if not block:
                first_line = number
            block.append(line)
    return cells
