from collections.abc import Callable
from typing import Any

import pytest

from lakepreflight.dbutils import DBUtils
from lakepreflight.errors import LakePreflightError, SecretError, UnsupportedFeatureError

VALUE = "invented-value"
SECRETS = {"demo": {"api_key": VALUE, "user": "invented-user"}, "empty": {}}


def test_get_returns_the_value_from_the_test() -> None:
    secrets = DBUtils(secrets=SECRETS).secrets
    assert secrets.get("demo", "api_key") == VALUE
    assert secrets.get(scope="demo", key="user") == "invented-user"


def test_list_gives_the_keys_of_a_scope() -> None:
    secrets = DBUtils(secrets=SECRETS).secrets
    assert [secret.key for secret in secrets.list("demo")] == ["api_key", "user"]
    assert secrets.list(scope="empty") == []


def test_list_scopes_gives_the_scope_names() -> None:
    assert [scope.name for scope in DBUtils(secrets=SECRETS).secrets.listScopes()] == [
        "demo",
        "empty",
    ]
    assert DBUtils().secrets.listScopes() == []


def test_changing_the_dictionary_later_does_not_change_the_secrets() -> None:
    supplied = {"demo": {"api_key": VALUE}}
    secrets = DBUtils(secrets=supplied).secrets
    supplied["demo"]["api_key"] = "changed"
    supplied["other"] = {}
    assert secrets.get("demo", "api_key") == VALUE
    assert len(secrets.listScopes()) == 1


# Misuse


@pytest.mark.parametrize(
    "call",
    [lambda secrets: secrets.get("dmo", "api_key"), lambda secrets: secrets.list("dmo")],
    ids=["get", "list"],
)
def test_missing_scope_is_an_error_that_says_what_exists(call: Callable[[Any], object]) -> None:
    with pytest.raises(SecretError) as error:
        call(DBUtils(secrets=SECRETS).secrets)
    assert "'dmo'" in str(error.value)
    assert "'demo', 'empty'" in str(error.value)


def test_missing_key_is_an_error_that_says_what_exists() -> None:
    with pytest.raises(SecretError) as error:
        DBUtils(secrets=SECRETS).secrets.get("demo", "api_ky")
    assert "'api_ky'" in str(error.value)
    assert "'api_key', 'user'" in str(error.value)


def test_without_secrets_from_the_test_every_scope_is_missing() -> None:
    with pytest.raises(SecretError, match="exist: none"):
        DBUtils().secrets.get("demo", "api_key")


@pytest.mark.parametrize("value", [VALUE.encode(), [VALUE], None])
def test_value_that_is_not_a_string_is_an_error(value: Any) -> None:
    with pytest.raises(SecretError, match=r"'api_key'.*'demo'.*string") as error:
        DBUtils(secrets={"demo": {"api_key": value}})
    assert VALUE not in str(error.value)


def test_forgetting_the_scope_is_an_error() -> None:
    supplied: Any = {"api_key": VALUE}
    with pytest.raises(SecretError, match=r"'api_key'.*dictionary") as error:
        DBUtils(secrets=supplied)
    assert VALUE not in str(error.value)


def test_values_are_never_shown() -> None:
    dbutils = DBUtils(secrets=SECRETS)
    secrets = dbutils.secrets
    shown = [repr(dbutils), repr(secrets), repr(secrets.list("demo")), repr(secrets.listScopes())]
    for scope, key in [("demo", "missing"), ("missing", "api_key")]:
        with pytest.raises(SecretError) as error:
            secrets.get(scope, key)
        shown.append(str(error.value))
    assert "invented" not in " ".join(shown)


def test_unsupported_secrets_call_is_an_error() -> None:
    with pytest.raises(UnsupportedFeatureError, match=r"dbutils\.secrets\.getBytes"):
        DBUtils(secrets=SECRETS).secrets.getBytes("demo", "api_key")


def test_secret_error_can_be_caught_as_a_lakepreflight_error() -> None:
    assert issubclass(SecretError, LakePreflightError)
