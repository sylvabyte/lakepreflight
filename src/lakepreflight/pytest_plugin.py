"""The `notebook` fixture for pytest.

pytest loads this module in every test run of every project that has LakePreflight
installed, so it must never import PySpark. Spark starts only when a test calls
`notebook.run`, and the shared session is never stopped here: later tests reuse it.
"""

import os
from collections.abc import Mapping
from pathlib import Path

import pytest

from lakepreflight.runner import RunResult, run_notebook


class NotebookRunner:
    """Runs notebooks for one test. `tmp_path` is the test's own temporary folder."""

    def __init__(self, *, project: Path, tmp_path: Path) -> None:
        self.project = project
        self.tmp_path = tmp_path

    def run(
        self,
        path: str | os.PathLike[str],
        *,
        widgets: Mapping[str, str] | None = None,
        secrets: Mapping[str, Mapping[str, str]] | None = None,
        paths: Mapping[str, str | os.PathLike[str]] | None = None,
    ) -> RunResult:
        """Run the notebook and return what it left behind.

        A relative `path` starts from the project folder, as relative `paths` targets do.
        """
        return run_notebook(
            self.project / path,
            widgets=widgets,
            secrets=secrets,
            paths=paths,
            project=self.project,
        )


@pytest.fixture
def notebook(request: pytest.FixtureRequest, tmp_path: Path) -> NotebookRunner:
    """Run Databricks notebooks in this test. The project folder is pytest's root folder."""
    return NotebookRunner(project=request.config.rootpath, tmp_path=tmp_path)
