"""Checks that the contract README and the saved answers in tests/contract/results/ agree.

The contract notebooks are run by hand on Databricks, so these checks only read files.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

CONTRACT = Path(__file__).parents[1] / "contract"
RESULT_FILES = sorted((CONTRACT / "results").glob("*.json"))

STATUS = re.compile(
    r"\*\*(?:(Checked) (\d{4}-\d{2}-\d{2}):"
    r"|(Not checked):"
    r"|(Not checked yet)\."
    r"|(Cannot be checked) on Free Edition)\*\*"
)
QUESTION = re.compile(r"^- `([a-z0-9_]+)`: ", re.MULTILINE)

# Details that must never be saved: who ran the notebook, and where.
PRIVATE = {
    "an email address": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "a UUID": r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b",
    "a long number, such as a workspace or run ID": r"\d{10,}",
    "a long hex string, such as a trace ID or token": r"[0-9a-fA-F]{20,}",
    "a Databricks token": r"dapi[0-9a-fA-F]{8,}",
    "a storage address": r"\b(?:s3a?|s3n|abfss?|wasbs?|gs)://",
    "a cloud host name": r"[\w-]+\.(?:cloud\.databricks\.com|azuredatabricks\.net"
    r"|gcp\.databricks\.com|amazonaws\.com|core\.windows\.net|googleapis\.com)",
    "a user folder": r"/Users/",
}


def section(text: str, heading: str) -> str:
    """The text under a `## heading`, up to the next heading of that level."""
    start = text.index(f"\n## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else None]


def read_questions(text: str) -> dict[str, tuple[str, str | None]]:
    """Each question ID with its status and, for a checked one, the date."""
    questions: dict[str, tuple[str, str | None]] = {}
    for line in section(text, "To check on real Databricks").splitlines():
        if not line.startswith("- "):
            continue
        name = QUESTION.match(line)
        if not name:
            raise ValueError(f"This question does not start with its ID: {line[:60]!r}")
        found = STATUS.findall(line)
        if len(found) != 1:
            raise ValueError(f"Question {name[1]!r} needs exactly one status, has {len(found)}.")
        if name[1] in questions:
            raise ValueError(f"Question {name[1]!r} is listed twice.")
        checked, date, *others = found[0]
        questions[name[1]] = (checked or next(filter(None, others)), date or None)
    return questions


def read_answers(data: dict[str, Any]) -> dict[str, set[str]]:
    """Each answered question ID with the dates of the runs that answered it."""
    runs = [data] if "answers" in data else list(data.values())
    answers: dict[str, set[str]] = {}
    for run in runs:
        for name in run["answers"]:
            answers.setdefault(name, set()).add(run["date"])
    return answers


def private_details(text: str) -> list[str]:
    return [
        f"{kind}: {found!r}"
        for kind, pattern in PRIVATE.items()
        for found in re.findall(pattern, text)
    ]


def readme() -> str:
    return (CONTRACT / "README.md").read_text(encoding="utf-8")


def all_answers() -> dict[str, set[str]]:
    answers: dict[str, set[str]] = {}
    for path in RESULT_FILES:
        for name, dates in read_answers(json.loads(path.read_text(encoding="utf-8"))).items():
            answers.setdefault(name, set()).update(dates)
    return answers


# The saved records


def test_there_are_saved_answers() -> None:
    assert len(RESULT_FILES) >= 6


@pytest.mark.parametrize("path", RESULT_FILES, ids=lambda path: path.name)
def test_results_file_is_valid_json_with_answers(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert read_answers(data)


@pytest.mark.parametrize("path", RESULT_FILES, ids=lambda path: path.name)
def test_results_file_holds_no_private_details(path: Path) -> None:
    assert private_details(path.read_text(encoding="utf-8")) == []


def test_every_checked_question_has_an_answer_from_that_date() -> None:
    answers = all_answers()
    missing = [
        f"{name} ({date})"
        for name, (status, date) in read_questions(readme()).items()
        if status == "Checked" and date not in answers.get(name, set())
    ]
    assert missing == []


def test_every_answer_belongs_to_a_question() -> None:
    assert sorted(set(all_answers()) - set(read_questions(readme()))) == []


def test_no_question_waiting_for_a_check_already_has_an_answer() -> None:
    # If one has, the run was saved but the README was not updated.
    answers = all_answers()
    waiting = [
        name
        for name, (status, _) in read_questions(readme()).items()
        if status == "Not checked yet" and name in answers
    ]
    assert waiting == []


def test_every_difference_kept_on_purpose_is_a_checked_question() -> None:
    questions = read_questions(readme())
    kept = QUESTION.findall(section(readme(), "Differences kept on purpose"))
    assert kept
    assert [name for name in kept if questions.get(name, ("", None))[0] != "Checked"] == []


# Misuse: the checks must catch what they look for


@pytest.mark.parametrize(
    "text",
    [
        "run by someone@example.com",
        "id 123e4567-e89b-12d3-a456-426614174000",
        "workspace 1234567890123456",
        "trace 0123456789abcdef0123456789abcdef",
        "token dapi0123456789abcdef",
        "at s3://example-bucket/data",
        "at abfss://data@example.dfs.core.windows.net/x",
        "at https://example-1234.cloud.databricks.com/",
        "in /Workspace/Users/someone/checks",
    ],
)
def test_private_details_are_found(text: str) -> None:
    assert private_details(text)


def test_placeholders_and_volume_paths_are_not_private_details() -> None:
    assert private_details("dbfs:<run>/ls/file.txt in /Volumes/workspace/demo/scratch") == []


QUESTIONS = "# Contract tests\n\n## To check on real Databricks\n\n{}\n\n## Next\n"


@pytest.mark.parametrize(
    ("line", "problem"),
    [
        ("- `fs_demo`: Does it? It does.", "exactly one status, has 0"),
        ("- `fs_demo`: **Checked 2026-12-25:** yes. **Not checked yet.**", "has 2"),
        ("- `fs_demo`: **Checked yesterday:** yes.", "has 0"),
        ("- fs_demo: **Not checked yet.**", "does not start with its ID"),
        ("- `fs_demo`: **Not checked yet.**\n- `fs_demo`: **Not checked yet.**", "listed twice"),
    ],
)
def test_badly_written_question_is_an_error(line: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        read_questions(QUESTIONS.format(line))


def test_questions_are_read_with_their_status_and_date() -> None:
    text = QUESTIONS.format(
        "- `a_one`: **Checked 2026-12-25:** yes.\n"
        "- `a_two`: **Not checked:** no scope.\n"
        "- `a_three`: **Not checked yet.**\n"
        "- `a_four`: **Cannot be checked on Free Edition**, which has no mounts."
    )
    assert read_questions(text) == {
        "a_one": ("Checked", "2026-12-25"),
        "a_two": ("Not checked", None),
        "a_three": ("Not checked yet", None),
        "a_four": ("Cannot be checked", None),
    }


def test_answers_are_read_from_one_run_or_several() -> None:
    one = {"date": "2026-12-25", "answers": {"a_one": 1}}
    several = {"job_run": one, "interactive_run": {"date": "2026-12-26", "answers": {"a_one": 2}}}
    assert read_answers(one) == {"a_one": {"2026-12-25"}}
    assert read_answers(several) == {"a_one": {"2026-12-25", "2026-12-26"}}
