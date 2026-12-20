"""Test configuration must direct all database access to a separate database."""

from secrets import token_urlsafe

import pytest

from kotiki.database import (
    database_url_from_environment,
    isolated_test_database_environment,
)


@pytest.fixture
def environment() -> dict[str, str]:
    return {
        "APP_ENV": "dev",
        "POSTGRES_DB": "kotiki",
        "POSTGRES_USER": "kotiki",
        "POSTGRES_PASSWORD": token_urlsafe(32),
        "TEST_POSTGRES_DB": "kotiki_test",
        "TEST_POSTGRES_USER": "kotiki_test",
        "TEST_POSTGRES_PASSWORD": token_urlsafe(32),
    }


@pytest.mark.parametrize(
    "key", ["TEST_POSTGRES_DB", "TEST_POSTGRES_USER", "TEST_POSTGRES_PASSWORD"]
)
def test_missing_test_configuration_never_falls_back_to_dev(
    environment: dict[str, str], key: str
) -> None:
    del environment[key]

    with pytest.raises(ValueError, match=key):
        isolated_test_database_environment(environment)


@pytest.mark.parametrize(
    ("app_key", "test_key"),
    [("POSTGRES_DB", "TEST_POSTGRES_DB"), ("POSTGRES_USER", "TEST_POSTGRES_USER")],
)
def test_test_configuration_cannot_reuse_dev_database_or_role(
    environment: dict[str, str], app_key: str, test_key: str
) -> None:
    environment[test_key] = environment[app_key]

    with pytest.raises(ValueError, match=test_key):
        isolated_test_database_environment(environment)


def test_tests_use_dedicated_credentials_without_changing_dev_configuration(
    environment: dict[str, str],
) -> None:
    overrides = isolated_test_database_environment(environment)
    url = database_url_from_environment(environment | overrides)

    assert url.database == "kotiki_test"
    assert url.username == "kotiki_test"
    assert url.password == environment["TEST_POSTGRES_PASSWORD"]
    assert environment["POSTGRES_DB"] == "kotiki"
    assert environment["POSTGRES_USER"] == "kotiki"
