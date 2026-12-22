"""The stand-in for `dbutils.secrets`, which knows only the secrets that a test supplies."""

import builtins
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from lakepreflight.dbutils.base import Part
from lakepreflight.errors import SecretError


@dataclass(frozen=True)
class SecretScope:
    name: str


@dataclass(frozen=True)
class SecretMetadata:
    key: str


def names(items: Iterable[str]) -> str:
    return ", ".join(map(repr, items)) or "none"


class Secrets(Part):
    """Secrets by scope and key. No error message here may contain a secret's value."""

    _path = "dbutils.secrets"

    def __init__(self, supplied: Mapping[str, Mapping[str, str]]) -> None:
        self._scopes: dict[str, dict[str, str]] = {}
        for scope, secrets in supplied.items():
            if not isinstance(secrets, Mapping):
                raise SecretError(
                    f"Secret scope {scope!r} must be a dictionary of keys and values, "
                    'such as {"my_scope": {"my_key": "my_value"}}.'
                )
            for key, value in secrets.items():
                if not isinstance(value, str):
                    raise SecretError(
                        f"Secret {key!r} in scope {scope!r} must be a string, "
                        f"not {type(value).__name__}."
                    )
            self._scopes[scope] = dict(secrets)

    def get(self, scope: str, key: str) -> str:
        secrets = self._find_scope(scope)
        if key not in secrets:
            raise SecretError(
                f"Secret {key!r} does not exist in scope {scope!r}. Supply it in the test. "
                f"Keys that exist: {names(secrets)}."
            )
        return secrets[key]

    # `builtins.list`, because `list` alone would mean the method in this class.
    def list(self, scope: str) -> builtins.list[SecretMetadata]:
        return [SecretMetadata(key) for key in self._find_scope(scope)]

    def listScopes(self) -> builtins.list[SecretScope]:
        return [SecretScope(name) for name in self._scopes]

    def _find_scope(self, scope: str) -> dict[str, str]:
        if scope not in self._scopes:
            raise SecretError(
                f"Secret scope {scope!r} does not exist. Supply it in the test. "
                f"Scopes that exist: {names(self._scopes)}."
            )
        return self._scopes[scope]
