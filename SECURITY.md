# Security policy

## Reporting a problem

Please do not report a security problem in a public issue. Report it privately through GitHub's [vulnerability report form](https://github.com/sylvabyte/lakepreflight/security/advisories/new). Only the maintainers can see it.

A useful report says:

- which version of LakePreflight, Python and PySpark you used,
- what happened, and what you expected instead,
- the smallest notebook and test that show the problem, with invented data and no real secrets.

LakePreflight is maintained by two volunteers. We will reply as soon as we can, work out a fix with you in private, and credit you when the fix is published, unless you would rather not be named.

## Supported versions

LakePreflight has no release yet, so fixes go to the `develop` branch. Once there are releases, fixes go to the latest one.

## What LakePreflight is not

LakePreflight runs a notebook as ordinary code on the computer that runs the tests, with the same access as the test itself. It is not a sandbox. It fakes `dbutils` and redirects the paths that Spark readers and writers and `dbutils.fs` use, but it cannot stop a notebook from doing anything else that Python can do, such as reading other files or using the network. Run only notebooks you would run yourself.

So a notebook that does harm when you run it is not a problem in LakePreflight. These are, and we want to hear about them:

- A write through Spark or `dbutils.fs` that lands outside the folders the test mapped, or inside the project folder, which LakePreflight promises to refuse.
- A secret value that the test supplied appearing in an error, a warning or other output. LakePreflight never shows secret values.
- A problem in the published package itself.

## Secrets in tests

LakePreflight never needs real credentials. Give tests invented secret values, such as `{"demo": {"api_key": "x"}}`, and never commit a real token or password.
