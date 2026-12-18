# LakePreflight

Test Databricks notebooks offline with pytest. No cluster, no token.

> **Early development.** There is nothing to install yet.

## What it will do

Run unmodified Databricks notebooks on your laptop or in CI, using:

- a local Spark session
- a realistic fake `dbutils`
- cloud paths redirected to local files

It will not replace testing on a real Databricks workspace. It is meant to catch mistakes before you get there.

## Development

You need [uv](https://docs.astral.sh/uv/) and Java 17. On Windows, work inside WSL2.

```bash
uv sync
uv run pytest                  # all tests
uv run pytest -m "not spark"   # fast tests, no Java needed
```

## About

An independent open-source project by [Sylvabyte Labs](https://github.com/sylvabyte). Not affiliated with or endorsed by Databricks.

Maintainers: Rajas Sanjay Ubhare ([@rajasubhare](https://github.com/rajasubhare)) and Mayankkumar Patel ([@mayankpatelcs](https://github.com/mayankpatelcs)).

Everyone taking part is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

Licensed under the [Apache License 2.0](LICENSE).
