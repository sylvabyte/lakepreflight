"""Read Databricks notebooks that were exported as `.py` source files."""

from pathlib import Path

from lakepreflight.errors import NotebookFormatError

HEADER = "# Databricks notebook source"
EXPORT_HINT = "Export the notebook from Databricks as a source file (.py)."


def read_source(path: Path) -> str:
    """Return the notebook's text, or raise if the file is not a notebook."""
    if path.suffix.lower() == ".ipynb":
        raise NotebookFormatError(
            f"{path} is a Jupyter notebook, which is not supported yet. {EXPORT_HINT}"
        )
    # "utf-8-sig" also drops the hidden marker (BOM) that some Windows editors add.
    source = path.read_text(encoding="utf-8-sig")
    if source.split("\n", 1)[0] != HEADER:
        raise NotebookFormatError(
            f'{path} is not a Databricks notebook: line 1 must be "{HEADER}". {EXPORT_HINT}'
        )
    return source
