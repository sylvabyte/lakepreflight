"""Check a release tag against the version in pyproject.toml, for release.yml.

Run from the repository root with the tag as its only argument, such as `v0.1.0a1`. It
prints `final=true` for a release such as 1.2.3, which goes to PyPI, or `final=false`
for a pre-release such as 1.2.3a1, which goes to TestPyPI. A final release must be tagged
on main and a pre-release on develop. Any other tag, version or branch fails, so nothing
is built or published. It uses only the standard library, because it runs before
anything is installed.
"""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

FINAL = re.compile(r"\d+\.\d+\.\d+")
PRE_RELEASE = re.compile(r"\d+\.\d+\.\d+(?:a|b|rc)\d+")
BRANCH = {"final": "main", "pre-release": "develop"}


def release_kind(tag: str, version: str) -> str:
    """'final' or 'pre-release'. Raises ValueError for anything that must not be published."""
    if tag != f"v{version}":
        raise ValueError(
            f"tag {tag!r} does not match version {version!r} in pyproject.toml. "
            f"Tag the release v{version}, or change the version first."
        )
    if FINAL.fullmatch(version):
        return "final"
    if PRE_RELEASE.fullmatch(version):
        return "pre-release"
    raise ValueError(
        f"version {version!r} cannot be published. Use a release such as 1.2.3 "
        "or a pre-release such as 1.2.3a1."
    )


def check_branch(tag: str, kind: str, commit: str = "HEAD") -> None:
    """Raises ValueError unless the commit is on the branch that this kind of release uses.

    It looks at origin's copy of the branch, which the release job has only after a
    checkout with fetch-depth: 0.
    """
    branch = BRANCH[kind]
    try:
        run = subprocess.run(
            ["git", "merge-base", "--is-ancestor", commit, f"refs/remotes/origin/{branch}"],
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        raise ValueError("git is needed to check the tag's branch, and it was not found") from None
    if run.returncode == 1:
        name = "final release" if kind == "final" else kind
        raise ValueError(
            f"{tag} is a {name}, so it must be tagged on {branch}, and the tagged commit is "
            f"not on {branch}. Delete the tag and tag a commit on {branch}."
        )
    if run.returncode != 0:
        raise ValueError(
            f"cannot see origin/{branch} ({run.stderr.strip()}). The release job's "
            "checkout needs fetch-depth: 0."
        )


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: release_version.py TAG", file=sys.stderr)
        return 2
    version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    try:
        kind = release_kind(argv[1], version)
        check_branch(argv[1], kind)
    except ValueError as error:
        print(f"::error::{error}", file=sys.stderr)  # GitHub shows ::error:: lines as errors
        return 1
    print(f"final={'true' if kind == 'final' else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
