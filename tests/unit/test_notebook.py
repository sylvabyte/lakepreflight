from pathlib import Path

import pytest

from lakepreflight.errors import LakePreflightError, NotebookFormatError
from lakepreflight.notebook import read_source

HEADER = "# Databricks notebook source\n"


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
