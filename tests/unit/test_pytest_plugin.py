from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

import pytest

from lakepreflight import pytest_plugin


class FakeRun:
    """Stands in for run_notebook, so that these tests need no Spark."""

    def __init__(self) -> None:
        self.calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def __call__(self, *args: Any, **kwargs: Any) -> str:
        self.calls.append((args, kwargs))
        return "the run result"


@pytest.fixture
def fake_run(monkeypatch: pytest.MonkeyPatch) -> FakeRun:
    fake = FakeRun()
    monkeypatch.setattr(pytest_plugin, "run_notebook", fake)
    return fake


def test_plugin_is_registered_for_pytest() -> None:
    (found,) = [e for e in entry_points(group="pytest11") if e.name == "lakepreflight"]
    assert found.value == "lakepreflight.pytest_plugin"


def test_pytest_loads_the_plugin_without_conftest_and_without_pyspark(
    pytester: pytest.Pytester,
) -> None:
    # A new process, so that only what pytest itself loads is in sys.modules.
    pytester.makepyfile(
        """
        import sys

        def test_inner(request, notebook):
            assert request.config.pluginmanager.hasplugin("lakepreflight")
            assert "pyspark" not in sys.modules
        """
    )
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(passed=1)


def test_tmp_path_is_the_tests_own(notebook: pytest_plugin.NotebookRunner, tmp_path: Path) -> None:
    assert notebook.tmp_path == tmp_path


def test_run_gives_its_arguments_to_run_notebook(
    notebook: pytest_plugin.NotebookRunner, fake_run: FakeRun, request: pytest.FixtureRequest
) -> None:
    root = request.config.rootpath
    result = notebook.run(
        "notebooks/daily_sales.py",
        widgets={"run_date": "2026-12-01"},
        secrets={"demo": {"api_key": "x"}},
        paths={"abfss://gold@acct.dfs.core.windows.net": notebook.tmp_path / "gold"},
    )
    assert result == "the run result"
    assert fake_run.calls == [
        (
            (root / "notebooks" / "daily_sales.py",),
            {
                "widgets": {"run_date": "2026-12-01"},
                "secrets": {"demo": {"api_key": "x"}},
                "paths": {"abfss://gold@acct.dfs.core.windows.net": notebook.tmp_path / "gold"},
                "project": root,
            },
        )
    ]


def test_widgets_secrets_and_paths_are_optional(
    notebook: pytest_plugin.NotebookRunner, fake_run: FakeRun
) -> None:
    notebook.run("notebook.py")
    _, kwargs = fake_run.calls[0]
    assert kwargs["widgets"] is None and kwargs["secrets"] is None and kwargs["paths"] is None


def test_project_is_pytests_root_folder_not_the_current_folder(
    notebook: pytest_plugin.NotebookRunner,
    fake_run: FakeRun,
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    notebook.run("notebooks/daily_sales.py")
    (path,), kwargs = fake_run.calls[0]
    assert kwargs["project"] == request.config.rootpath
    assert path == request.config.rootpath / "notebooks" / "daily_sales.py"


def test_absolute_notebook_path_is_kept(
    notebook: pytest_plugin.NotebookRunner, fake_run: FakeRun, tmp_path: Path
) -> None:
    notebook.run(tmp_path / "notebook.py")
    (path,), _ = fake_run.calls[0]
    assert path == tmp_path / "notebook.py"


# Misuse


def test_widgets_must_be_given_by_name(
    notebook: pytest_plugin.NotebookRunner, fake_run: FakeRun
) -> None:
    with pytest.raises(TypeError):
        notebook.run("notebook.py", {"run_date": "2026-12-01"})  # type: ignore[misc]
    assert fake_run.calls == []


@pytest.mark.parametrize("name", ["widget", "project"])
def test_unknown_argument_is_an_error(
    notebook: pytest_plugin.NotebookRunner, fake_run: FakeRun, name: str
) -> None:
    with pytest.raises(TypeError, match=name):
        notebook.run("notebook.py", **{name: {}})
    assert fake_run.calls == []


def test_without_the_plugin_there_is_no_notebook_fixture(pytester: pytest.Pytester) -> None:
    pytester.makepyfile("def test_inner(notebook):\n    pass\n")
    result = pytester.runpytest_subprocess("-p", "no:lakepreflight")
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*fixture 'notebook' not found*"])
