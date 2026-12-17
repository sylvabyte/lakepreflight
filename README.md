# LakePreflight

Test Databricks notebooks offline with pytest. No cluster, no token.

> **Early development.** There is nothing to install yet.

## What it will do

Run unmodified Databricks notebooks on your laptop or in CI, using:

- a local Spark session
- a realistic fake `dbutils`
- cloud paths redirected to local files

It will not replace testing on a real Databricks workspace. It is meant to catch mistakes before you get there.

## About

An independent open-source project by [Sylvabyte Labs](https://github.com/sylvabyte). Not affiliated with or endorsed by Databricks.
