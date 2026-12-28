"""Check a release tag against the version in pyproject.toml, for release.yml.

Run from the repository root with the tag as its only argument, such as `v0.1.0a1`. It
prints `final=true` for a release such as 1.2.3, which goes to PyPI, or `final=false`
for a pre-release such as 1.2.3a1, which goes to TestPyPI. Any other tag or version
fails, so nothing is built or published. It uses only the standard library, because it
runs before anything is installed.
"""

import re
import sys
import tomllib
from pathlib import Path

FINAL = re.compile(r"\d+\.\d+\.\d+")
PRE_RELEASE = re.compile(r"\d+\.\d+\.\d+(?:a|b|rc)\d+")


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


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: release_version.py TAG", file=sys.stderr)
        return 2
    version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    try:
        kind = release_kind(argv[1], version)
    except ValueError as error:
        print(f"::error::{error}", file=sys.stderr)  # GitHub shows ::error:: lines as errors
        return 1
    print(f"final={'true' if kind == 'final' else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
