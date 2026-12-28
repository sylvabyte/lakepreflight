"""The release workflow publishes only what it should, where it should.

`.github/workflows/release.yml` runs when a maintainer pushes a tag such as `v0.1.0a1`.
It runs CI, checks the tag against pyproject.toml and against its branch (main for a
final release, develop for a pre-release), builds once, then publishes a pre-release to
TestPyPI or a final release to PyPI. These tests read the workflow as text, because the
project has no YAML library. The branch tests use a small Git repository of their own.
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
SCRIPT = ROOT / ".github" / "scripts" / "release_version.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_version", SCRIPT)
    assert spec is not None and spec.loader is not None, f"{SCRIPT} is missing"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def jobs(workflow: str) -> dict[str, str]:
    """Each job's id and its text, from the `jobs:` block."""
    block = workflow.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([\w-]+):\n", block, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def unpinned(workflow: str) -> list[str]:
    """`uses:` lines that do not name a full commit with its version in a comment."""
    lines = re.findall(r"uses: *(\S.*)$", workflow, flags=re.MULTILINE)
    pinned = re.compile(r"[\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+(\.\d+)*")
    local = re.compile(r"\./\.github/workflows/[\w.-]+\.ya?ml")
    return [line for line in lines if not (pinned.fullmatch(line) or local.fullmatch(line))]


# setup-uv sets these, but not for a tag push, where it turns its cache off. The release
# runs CI for a tag, so a job may pass them on only when they are set.
SETUP_UV_VARIABLES = ("UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR")


def passed_even_when_empty(run: str) -> list[str]:
    """setup-uv variables passed on as "NAME=$NAME", without ${NAME:+...} around them."""
    found = []
    for name in SETUP_UV_VARIABLES:
        for match in re.finditer(rf'"{name}=\${name}"', run):
            if not run[: match.start()].endswith(f"${{{name}:+"):
                found.append(name)
    return found


def changelog_problem(markdown: str, version: str) -> str | None:
    """A released version needs its own entry; a development version needs Unreleased."""
    if ".dev" in version:
        return None if re.search(r"^## Unreleased$", markdown, re.MULTILINE) else "no Unreleased"
    if re.search(rf"^## {re.escape(version)} - \d{{4}}-\d{{2}}-\d{{2}}$", markdown, re.MULTILINE):
        return None
    return f"no '## {version} - YYYY-MM-DD' entry"


def version() -> str:
    match = re.search(r'^version = "([^"]+)"$', read(ROOT / "pyproject.toml"), re.MULTILINE)
    assert match is not None
    return match.group(1)


def git(repo: Path, *args: str) -> str:
    run = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return run.stdout.strip()


@pytest.fixture
def commits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """A repository like the release job's checkout, run from its folder.

    One commit is only on main, as a merge from a pull request is, and one is only on
    develop. Both branches exist only as origin's copies, as after a full fetch.
    """
    if shutil.which("git") is None:
        pytest.skip("needs git")
    # No settings from this computer, such as commit signing, and an invented author.
    (tmp_path / "empty.gitconfig").write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty.gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test Maintainer")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "maintainer@example.invalid")
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "commit", "-q", "--allow-empty", "-m", "start")
    start = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "-q", "--allow-empty", "-m", "new work")
    found = {"develop": git(repo, "rev-parse", "HEAD")}
    git(repo, "checkout", "-q", "--detach", start)
    git(repo, "commit", "-q", "--allow-empty", "-m", "merge into main")
    found["main"] = git(repo, "rev-parse", "HEAD")
    for branch, commit in found.items():
        git(repo, "update-ref", f"refs/remotes/origin/{branch}", commit)
    monkeypatch.chdir(repo)
    return found


# The tag check that release.yml runs before building


def test_a_final_version_goes_to_pypi() -> None:
    assert load_script().release_kind("v1.2.3", "1.2.3") == "final"


@pytest.mark.parametrize("pre", ["0.1.0a1", "0.1.0b2", "1.0.0rc1"])
def test_a_pre_release_goes_to_testpypi(pre: str) -> None:
    assert load_script().release_kind(f"v{pre}", pre) == "pre-release"


def test_a_final_release_may_be_tagged_on_main(commits: dict[str, str]) -> None:
    load_script().check_branch("v1.2.3", "final", commits["main"])


def test_a_pre_release_may_be_tagged_on_develop(commits: dict[str, str]) -> None:
    load_script().check_branch("v1.2.3a1", "pre-release", commits["develop"])


@pytest.mark.parametrize(
    ("branch", "wanted", "out"),
    [("develop", "0.1.0a1", "final=false"), ("main", "1.0.0", "final=true")],
)
def test_the_script_prints_what_release_yml_reads(
    commits: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    branch: str,
    wanted: str,
    out: str,
) -> None:
    git(Path.cwd(), "checkout", "-q", "--detach", commits[branch])
    Path("pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "{wanted}"\n')
    assert load_script().main(["release_version.py", f"v{wanted}"]) == 0
    assert capsys.readouterr().out == f"{out}\n"


# The workflow itself


def test_every_action_is_pinned_to_a_commit() -> None:
    for name in ("ci.yml", "release.yml"):
        assert unpinned(read(WORKFLOWS / name)) == [], name


def test_the_release_runs_only_for_version_tags() -> None:
    workflow = read(WORKFLOWS / "release.yml")
    assert re.search(r'^on:\n  push:\n    tags: \["v\*"\]\n\n', workflow, re.MULTILINE)


def test_ci_can_be_run_by_the_release() -> None:
    on = read(WORKFLOWS / "ci.yml").split("\npermissions:", 1)[0]
    assert "\n  workflow_call:\n" in on


def test_ci_runs_before_the_build_and_the_tag_is_checked_before_building() -> None:
    steps = jobs(read(WORKFLOWS / "release.yml"))
    assert "uses: ./.github/workflows/ci.yml" in steps["ci"]
    build = steps["build"]
    assert "needs: ci" in build
    assert build.index("release_version.py") < build.index("uv build")


def test_the_build_fetches_both_branches_before_the_tag_is_checked() -> None:
    # Without the full history, the checkout has neither origin/main nor origin/develop.
    build = jobs(read(WORKFLOWS / "release.yml"))["build"]
    assert re.search(
        r"actions/checkout@\S+ # v[\d.]+\n {8}with:\n( {10}\S.*\n)*? {10}fetch-depth: 0\n", build
    )
    assert build.index("fetch-depth: 0") < build.index("release_version.py")


def test_only_the_publish_jobs_may_log_in_to_pypi() -> None:
    workflow = read(WORKFLOWS / "release.yml")
    assert "\npermissions:\n  contents: read\n" in workflow
    with_token = {job for job, text in jobs(workflow).items() if "id-token: write" in text}
    assert with_token == {"publish-testpypi", "publish-pypi"}


def test_each_publish_job_has_its_own_environment_and_index() -> None:
    steps = jobs(read(WORKFLOWS / "release.yml"))
    test, real = steps["publish-testpypi"], steps["publish-pypi"]
    assert "needs: build" in test and "needs: build" in real
    assert "name: testpypi" in test and "name: pypi" in real
    assert "needs.build.outputs.final == 'false'" in test
    assert "needs.build.outputs.final == 'true'" in real
    assert "repository-url: https://test.pypi.org/legacy/" in test
    assert "repository-url" not in real  # PyPI is the publish action's default


def test_the_offline_job_passes_setup_uv_variables_only_when_set() -> None:
    offline = jobs(read(WORKFLOWS / "ci.yml"))["offline-example"]
    for name in SETUP_UV_VARIABLES:
        assert f'${{{name}:+"{name}=${name}"}}' in offline, name
    assert passed_even_when_empty(offline) == []


@pytest.mark.skipif(
    shutil.which("sh") is None, reason="needs a POSIX shell, as CI's Linux jobs have"
)
@pytest.mark.parametrize(
    ("value", "arguments"), [(None, ""), ("", ""), ("/tmp/c", "UV_CACHE_DIR=/tmp/c")]
)
def test_an_unset_variable_adds_no_argument(value: str | None, arguments: str) -> None:
    env = {k: v for k, v in os.environ.items() if k != "UV_CACHE_DIR"}
    if value is not None:
        env["UV_CACHE_DIR"] = value
    script = 'set -- ${UV_CACHE_DIR:+"UV_CACHE_DIR=$UV_CACHE_DIR"}; printf %s "$*"'
    run = subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True, check=True)
    assert run.stdout == arguments


# CHANGELOG.md


def test_the_changelog_has_an_entry_for_this_version() -> None:
    assert changelog_problem(read(ROOT / "CHANGELOG.md"), version()) is None


def test_the_readme_links_to_the_changelog() -> None:
    assert "https://github.com/sylvabyte/lakepreflight/blob/main/CHANGELOG.md" in read(
        ROOT / "README.md"
    )


# Misuse: what must never be published, and what each check must catch


@pytest.mark.parametrize(
    ("tag", "wanted", "message"),
    [
        ("v0.1.0a2", "0.1.0a1", "does not match"),
        ("0.1.0a1", "0.1.0a1", "does not match"),
        ("v0.1.0.dev0", "0.1.0.dev0", "cannot be published"),
        ("v0.1.0+local", "0.1.0+local", "cannot be published"),
    ],
)
def test_a_wrong_tag_or_version_is_refused(tag: str, wanted: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        load_script().release_kind(tag, wanted)


def test_a_refused_tag_prints_nothing_for_release_yml_and_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "0.1.0a1"\n')
    monkeypatch.chdir(tmp_path)
    assert load_script().main(["release_version.py", "v9.9.9"]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "does not match" in err


def test_a_final_release_tagged_on_develop_is_refused(commits: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="v1.2.3 is a final release, so it must be tagged on main"):
        load_script().check_branch("v1.2.3", "final", commits["develop"])


def test_a_pre_release_tagged_on_main_is_refused(commits: dict[str, str]) -> None:
    with pytest.raises(
        ValueError, match="v1.2.3a1 is a pre-release, so it must be tagged on develop"
    ):
        load_script().check_branch("v1.2.3a1", "pre-release", commits["main"])


def test_a_checkout_without_the_branches_is_refused(commits: dict[str, str]) -> None:
    git(Path.cwd(), "update-ref", "-d", "refs/remotes/origin/main")
    with pytest.raises(ValueError, match="cannot see origin/main.*fetch-depth: 0"):
        load_script().check_branch("v1.2.3", "final", commits["main"])


def test_a_tag_on_the_wrong_branch_prints_nothing_for_release_yml_and_fails(
    commits: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    git(Path.cwd(), "checkout", "-q", "--detach", commits["develop"])
    Path("pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.0.0"\n')
    assert load_script().main(["release_version.py", "v1.0.0"]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "::error::v1.0.0 is a final release, so it must be tagged on main" in err


def test_the_script_needs_exactly_one_tag(capsys: pytest.CaptureFixture[str]) -> None:
    assert load_script().main(["release_version.py"]) == 2
    assert "usage" in capsys.readouterr().err


def test_a_variable_passed_even_when_empty_is_found() -> None:
    run = (
        'sudo env "UV_CACHE_DIR=$UV_CACHE_DIR" '
        '${UV_PYTHON_INSTALL_DIR:+"UV_PYTHON_INSTALL_DIR=$UV_PYTHON_INSTALL_DIR"} unshare'
    )
    assert passed_even_when_empty(run) == ["UV_CACHE_DIR"]


def test_an_action_pinned_to_a_tag_is_found() -> None:
    workflow = (
        "    - uses: actions/checkout@v4\n"
        "    - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1\n"
        "    - uses: ./.github/workflows/ci.yml\n"
        "    - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n"
    )
    assert unpinned(workflow) == [
        "actions/checkout@v4",
        "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
    ]


@pytest.mark.parametrize(
    ("markdown", "wanted"),
    [("# Changelog\n\n## 0.1.0a1\n", "0.1.0a1"), ("# Changelog\n", "0.2.0.dev0")],
)
def test_a_changelog_without_the_entry_is_found(markdown: str, wanted: str) -> None:
    assert changelog_problem(markdown, wanted) is not None


def test_the_script_runs_on_the_python_of_the_release_job() -> None:
    # release.yml runs it with the runner's own python3, before uv installs anything,
    # so it may use only the standard library.
    imports = re.findall(r"^(?:from|import) (\w+)", read(SCRIPT), re.MULTILINE)
    assert set(imports) <= set(sys.stdlib_module_names) | {"__future__"}
