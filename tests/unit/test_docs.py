"""The README says only what the project can back up.

The README is also the project's page on PyPI, where relative links do not work, so it
links to files on GitHub instead. These tests check that each of those files exists in
this checkout, that the support matrix matches CI and pyproject.toml, and that the words
the project must never use are not used.
"""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
GITHUB = "https://github.com/sylvabyte/lakepreflight/"
LINK = re.compile(r"\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6} +(.+?) *$", re.MULTILINE)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading: lower case, punctuation dropped, spaces as -."""
    kept = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return kept.replace(" ", "-")


def anchors(markdown: str) -> set[str]:
    return {slug(heading) for heading in HEADING.findall(markdown)}


def sections(markdown: str) -> dict[str, str]:
    """The text under each `## ` heading, up to the next one."""
    parts = re.split(r"^## +(.+?) *$", markdown, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def broken_links(markdown: str, folder: Path, *, relative_allowed: bool) -> list[str]:
    problems = []
    for target in LINK.findall(markdown):
        if target.startswith(GITHUB):
            match = re.fullmatch(r"(blob|tree)/main/([^#]+)(?:#(.+))?", target[len(GITHUB) :])
            if match is None:
                continue  # a GitHub page such as issues, not a file
            kind, name, anchor = match.groups()
            path = ROOT / name
        elif target.startswith(("http://", "https://", "mailto:")):
            continue  # outside this repository, and the tests have no network
        elif target.startswith("#"):
            if slug(target[1:]) not in anchors(markdown):
                problems.append(f"{target}: no such heading")
            continue
        elif not relative_allowed:
            problems.append(f"{target}: relative links do not work on PyPI; link to GitHub")
            continue
        else:
            name, _, anchor = target.partition("#")
            kind, path = "", folder / name
        if kind == "tree" and not path.is_dir():
            problems.append(f"{target}: no such folder")
        elif kind != "tree" and not path.is_file():
            problems.append(f"{target}: no such file")
        elif anchor and slug(anchor) not in anchors(read(path)):
            problems.append(f"{target}: no such heading in {path.name}")
    return problems


def sandbox_claims(markdown: str) -> list[str]:
    """Sentences that use the word sandbox without saying the library is not one."""
    sentences = re.split(r"(?<=[.!?])\s+", markdown)
    return [s for s in sentences if "sandbox" in s.lower() and "not" not in s.lower()]


def install_note_problem(markdown: str, version: str) -> str | None:
    """Until a final version exists, the README must say that PyPI does not have it."""
    final = re.fullmatch(r"\d+\.\d+\.\d+", version) is not None
    has_note = "not on pypi yet" in markdown.lower()
    if final and has_note:
        return f"version {version} is a release, so remove the 'not on PyPI yet' note"
    if not final and not has_note:
        return f"version {version} is not released, so say that it is not on PyPI yet"
    return None


# PyPI shows the README's images only from a full address, so they come from main.
RAW = "https://raw.githubusercontent.com/sylvabyte/lakepreflight/main/"
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")


def image_problems(markdown: str, root: Path) -> list[str]:
    """Images without alt text, not served from main, or missing from this checkout."""
    problems = []
    for alt, target in IMAGE.findall(markdown):
        if not alt.strip():
            problems.append(f"{target}: no alt text")
        if not target.startswith(RAW):
            problems.append(f"{target}: use {RAW}..., so that PyPI shows it")
        elif not (root / target[len(RAW) :]).is_file():
            problems.append(f"{target}: no such file")
    return problems


def timestamp_mentions_outside(markdown: str, section: str) -> list[str]:
    return [
        heading
        for heading, body in sections(markdown).items()
        if heading != section and "timestamp" in body.lower()
    ]


def ci_matrix() -> set[tuple[str, str]]:
    ci = read(ROOT / ".github" / "workflows" / "ci.yml")
    return set(re.findall(r'\{ python: "([\d.]+)", pyspark: "([\d.]+)" \}', ci))


def readme_matrix(markdown: str) -> set[tuple[str, str]]:
    table = sections(markdown).get("Supported versions", "")
    return set(re.findall(r"^\| *(3\.\d+) *\| *(\d+\.\d+) *\|", table, flags=re.MULTILINE))


def pyproject() -> dict:  # type: ignore[type-arg]
    return tomllib.loads(read(ROOT / "pyproject.toml"))


def ci_checks() -> list[str]:
    """The commands the checks job runs, as a contributor types them, without --locked."""
    ci = read(ROOT / ".github" / "workflows" / "ci.yml")
    job = ci.split("\n  checks:\n", 1)[1].split("\n\n", 1)[0]
    commands = re.findall(r"^\s+- run: (.+)$", job, flags=re.MULTILINE)
    return [c.replace(" --locked", "") for c in commands if c != "uv sync --locked"]


def missing_commands(markdown: str) -> list[str]:
    """CI's checks, and one command per CI PySpark version, that the text does not show."""
    wanted = ci_checks() + [
        f'uv run --isolated --python {python} --with "pyspark=={pyspark}.*" pytest'
        for python, pyspark in sorted(ci_matrix())
    ]
    return [command for command in wanted if command not in markdown]


def minor(version: str) -> tuple[int, int]:
    major, minor_part = version.split(".")[:2]
    return int(major), int(minor_part)


# The README


def test_every_readme_link_points_at_a_file_in_this_repository() -> None:
    assert broken_links(read(README), ROOT, relative_allowed=False) == []


def test_the_readme_support_matrix_is_what_ci_tests() -> None:
    matrix = ci_matrix()
    assert matrix, "no PySpark jobs found in ci.yml"
    assert readme_matrix(read(README)) == matrix


def test_ci_and_pyproject_agree_on_the_versions() -> None:
    matrix = ci_matrix()
    meta = pyproject()["project"]
    spark = " ".join(meta["optional-dependencies"]["spark"])
    lowest, below = re.fullmatch(r"pyspark>=([\d.]+),<([\d.]+)", spark).groups()  # type: ignore[union-attr]
    newest = max(minor(pyspark) for _, pyspark in matrix)
    assert minor(lowest) == min(minor(pyspark) for _, pyspark in matrix)
    assert minor(below) == (newest[0], newest[1] + 1), "PySpark allowed beyond what CI tests"
    classifiers = {
        c.rsplit(" :: ", 1)[1]
        for c in meta["classifiers"]
        if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", c)
    }
    assert classifiers == {python for python, _ in matrix}


def test_the_readme_names_java_and_the_systems_ci_uses() -> None:
    ci = read(ROOT / ".github" / "workflows" / "ci.yml")
    support = sections(read(README))["Supported versions"]
    assert set(re.findall(r'java-version: "(\d+)"', ci)) == {"17"}
    assert "Java 17" in support
    assert "os: [windows-latest, macos-latest]" in ci
    assert "Windows" in support and "macOS" in support


def test_the_readme_says_notebooks_run_as_ordinary_code() -> None:
    text = read(README)
    assert "ordinary code" in text
    assert "not a sandbox" in text
    assert sandbox_claims(text) == []


def test_the_readme_mentions_timestamps_only_as_a_limitation() -> None:
    assert timestamp_mentions_outside(read(README), "Limitations") == []


def test_the_readme_says_whether_pypi_has_this_version() -> None:
    assert install_note_problem(read(README), pyproject()["project"]["version"]) is None


def test_the_readme_shows_the_quick_start_recording() -> None:
    readme = read(README)
    assert f"{RAW}docs/images/quickstart.gif)" in readme
    assert image_problems(readme, ROOT) == []


# CONTRIBUTING.md, which is read on GitHub, where relative links work


def test_every_contributing_link_points_at_a_file_in_this_repository() -> None:
    assert broken_links(read(ROOT / "CONTRIBUTING.md"), ROOT, relative_allowed=True) == []


def test_contributing_shows_every_check_that_ci_runs() -> None:
    assert ci_checks(), "no commands found in the checks job of ci.yml"
    assert missing_commands(read(ROOT / "CONTRIBUTING.md")) == []


def test_the_readme_links_to_contributing() -> None:
    assert f"{GITHUB}blob/main/CONTRIBUTING.md" in read(README)


# SECURITY.md

REPORT_FORM = f"{GITHUB}security/advisories/new"


def security_problems(markdown: str) -> list[str]:
    problems = []
    if REPORT_FORM not in markdown:
        problems.append("no link to the private report form")
    if "not a sandbox" not in markdown:
        problems.append("does not say that LakePreflight is not a sandbox")
    return problems + [f"sandbox claim: {s}" for s in sandbox_claims(markdown)]


def test_every_security_link_points_at_a_file_in_this_repository() -> None:
    assert broken_links(read(ROOT / "SECURITY.md"), ROOT, relative_allowed=True) == []


def test_security_says_how_to_report_and_what_lakepreflight_is_not() -> None:
    assert security_problems(read(ROOT / "SECURITY.md")) == []


def test_the_readme_and_contributing_link_to_security() -> None:
    assert f"{GITHUB}blob/main/SECURITY.md" in read(README)
    assert "](SECURITY.md)" in read(ROOT / "CONTRIBUTING.md")


@pytest.mark.parametrize("name", ["README.md", "CONTRIBUTING.md", "SECURITY.md"])
def test_no_document_calls_lakepreflight_a_sandbox(name: str) -> None:
    assert sandbox_claims(read(ROOT / name)) == []


# Misuse: each check must catch the mistake it is there for


def test_a_security_policy_without_a_report_form_is_found() -> None:
    assert security_problems("Open an issue. LakePreflight is a sandbox.") == [
        "no link to the private report form",
        "does not say that LakePreflight is not a sandbox",
        "sandbox claim: LakePreflight is a sandbox.",
    ]


def test_a_check_missing_from_the_guide_is_found() -> None:
    assert ci_checks() == ["uv run ruff check .", "uv run ruff format --check .",
                           "uv run mypy", "uv build"]  # fmt: skip
    missing = missing_commands("uv run ruff check .\nuv run mypy\n")
    assert "uv run ruff format --check ." in missing
    assert 'uv run --isolated --python 3.11 --with "pyspark==3.5.*" pytest' in missing
    assert "uv run ruff check ." not in missing


def test_a_link_to_a_missing_file_or_heading_is_found(tmp_path: Path) -> None:
    (tmp_path / "other.md").write_text("# Other\n\n## Real part\n")
    markdown = (
        "# Title\n"
        f"[a]({GITHUB}blob/main/no/such/file.md) [b]({GITHUB}tree/main/README.md) "
        f"[c]({GITHUB}blob/main/README.md#no-such-heading) [d](#nowhere) [e](other.md) "
        f"[f](other.md#real-part) [g]({GITHUB}issues) [h](https://example.com)\n"
    )
    assert broken_links(markdown, tmp_path, relative_allowed=False) == [
        f"{GITHUB}blob/main/no/such/file.md: no such file",
        f"{GITHUB}tree/main/README.md: no such folder",
        f"{GITHUB}blob/main/README.md#no-such-heading: no such heading in README.md",
        "#nowhere: no such heading",
        "other.md: relative links do not work on PyPI; link to GitHub",
        "other.md#real-part: relative links do not work on PyPI; link to GitHub",
    ]
    assert broken_links(markdown, tmp_path, relative_allowed=True)[4:] == []


def test_a_support_matrix_that_differs_from_ci_is_found() -> None:
    wrong = "## Supported versions\n\n| Python | PySpark |\n| --- | --- |\n| 3.11 | 3.5 |\n"
    assert readme_matrix(wrong) == {("3.11", "3.5")}
    assert readme_matrix(wrong) != ci_matrix()


def test_calling_the_library_a_sandbox_is_found() -> None:
    assert sandbox_claims("It runs code safely in a sandbox. That is all.") == [
        "It runs code safely in a sandbox."
    ]
    assert sandbox_claims("LakePreflight is not a sandbox.") == []


@pytest.mark.parametrize(
    ("markdown", "version"),
    [("Install it: not on PyPI yet.", "0.1.0"), ("Install it with pip.", "0.1.0a1")],
)
def test_a_wrong_install_note_is_found(markdown: str, version: str) -> None:
    assert install_note_problem(markdown, version) is not None


def test_an_image_pypi_cannot_show_or_that_is_missing_is_found(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "here.gif").write_bytes(b"GIF89a")
    markdown = (
        "![A recording.](docs/here.gif)\n"
        f"![]({RAW}docs/here.gif)\n"
        f"![A recording.]({RAW}docs/gone.gif)\n"
        "![A recording.](https://raw.githubusercontent.com/sylvabyte/lakepreflight/develop/docs/here.gif)\n"
        f"![A recording.]({RAW}docs/here.gif)\n"
    )
    assert image_problems(markdown, tmp_path) == [
        f"docs/here.gif: use {RAW}..., so that PyPI shows it",
        f"{RAW}docs/here.gif: no alt text",
        f"{RAW}docs/gone.gif: no such file",
        "https://raw.githubusercontent.com/sylvabyte/lakepreflight/develop/docs/here.gif: "
        f"use {RAW}..., so that PyPI shows it",
    ]


def test_a_timestamp_claim_outside_the_limitations_is_found() -> None:
    markdown = "## Features\n\nTimestamps work.\n\n## Limitations\n\nTimestamps differ.\n"
    assert timestamp_mentions_outside(markdown, "Limitations") == ["Features"]
