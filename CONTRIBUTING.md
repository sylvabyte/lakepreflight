# Contributing to LakePreflight

Thank you for helping. Bug reports, small fixes and notebooks that LakePreflight cannot run yet are all welcome.

## Before you start

- **Found a bug, or a difference from Databricks?** Open an issue with the bug report form. The smallest notebook and test that show the problem help most. Use invented data only.
- **Want to add a feature?** Open an issue with the feature request form first, so that we can agree on it before you spend time on it.
- **Found a security problem?** Do not open a public issue. Report it privately, as the [security policy](SECURITY.md) explains.
- **A new dependency** needs the agreement of both maintainers. LakePreflight depends only on pytest, plus PySpark through the `spark` extra.

## Set up

You need Git, [uv](https://docs.astral.sh/uv/) and Java 17. On Windows, work inside WSL2, because local Spark does not work well on plain Windows.

```bash
git clone https://github.com/sylvabyte/lakepreflight.git
cd lakepreflight
uv python install 3.11 3.12
uv sync
```

`uv sync` creates the project's own environment, with PySpark and the development tools.

## Run the checks

CI runs all of these on every pull request. Run them before you push:

```bash
uv run pytest                       # every test; Spark tests need Java 17
uv run pytest -m "not spark"        # only the fast tests, which need no Spark or Java
uv run pytest examples/retail_sales # the example, which is a project of its own
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv build                            # build the wheel and the source package into dist/
```

To test another supported version without changing your environment, run the tests in a temporary one. CI tests these three:

```bash
uv run --isolated --python 3.11 --with "pyspark==3.5.*" pytest
uv run --isolated --python 3.12 --with "pyspark==4.0.*" pytest
uv run --isolated --python 3.12 --with "pyspark==4.1.*" pytest
```

## Where things are

- `src/lakepreflight/`: the library. Importing it must never import PySpark, because pytest loads the plugin in every test run. Import PySpark inside the functions that need it.
- `tests/unit/`: fast tests that need no Spark or Java. CI also runs them on Windows and macOS.
- `tests/spark/`: tests that start Spark. Mark them with `pytest.mark.spark`.
- `tests/contract/`: notebooks that are run by hand on real Databricks, never in CI. Their [README](tests/contract/README.md) lists what has been checked.
- `examples/`: sample projects that use invented data.

Test file names must be unique across `tests/unit` and `tests/spark`, because neither folder is a package. Two files with the same name stop pytest from collecting the tests.

## How to make a change

- **Start with a failing test.** Write the test, see it fail, then make it pass.
- **Add a test that misuse raises an error.** Every feature needs one, such as a wrong argument or a widget that does not exist.
- **Never skip silently.** A notebook feature that LakePreflight cannot run must raise a clear error that names the notebook line and says what to do.
- **Do not loosen, skip or delete a failing test** to make it pass. Say in the pull request what it shows instead.
- **When you are not sure how real Databricks behaves,** say so, and add the question to the contract README rather than guessing.
- **Document only what the tests cover.**
- **Keep it simple.** Add an abstraction only once two callers need it.
- **Use original code and invented data only.** This repository is public, so never commit secrets, tokens, workspace names, email addresses or other personal details.

## Contract checks on real Databricks

The notebooks in `tests/contract/` compare LakePreflight with a real workspace. The [contract README](tests/contract/README.md) says how to run each one. Before you save an answer in `tests/contract/results/`, remove workspace names, user names, email addresses, IDs and tokens. `tests/unit/test_contract_records.py` checks the saved files for some of these, but names must still be removed by hand.

## Pull requests

1. Create a branch from `develop`, such as `fix/path-mapping` or `docs/widgets`.
2. Keep the change small enough to review in about 20 minutes.
3. Open a pull request into `develop`. Its description starts with "This PR has below changes:" and a numbered list, as the template shows.
4. All required CI checks must pass, and a maintainer must approve the pull request.
5. A maintainer merges it with a merge commit.

`main` receives only releases, through a pull request from `develop`. A final release such as `v0.1.0` is tagged on `main`, and a pre-release such as `v0.1.0a1` on `develop`. The release workflow refuses a tag on the wrong branch before it builds anything.

## Code of Conduct and license

Everyone taking part is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

LakePreflight is licensed under the [Apache License 2.0](LICENSE). Unless you say otherwise, a contribution you submit is licensed under the same terms, as section 5 of the license describes.
