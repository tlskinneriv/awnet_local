"""Configuration for Ambient Weather Local manual tests."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from pytest_socket import enable_socket, socket_allow_hosts

from custom_components.awnet_local.const import DOMAIN
from tests_manual.custom_components.awnet_local.helpers import (
    CONFIG_DATA,
    HA_HOST,
    configure_us_units,
    create_entry,
    get_access_token,
    get_existing_entry,
    request_ha_json,
    wait_for_ha,
)

if TYPE_CHECKING:
    from collections.abc import Generator


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register options for interactive integration tests."""
    parser.addoption(
        "--keep-integration",
        action="store_true",
        default=False,
        help="Keep the integration config entry after the test",
    )

    parser.addoption(
        "--remove-integration",
        action="store_true",
        default=False,
        help="Remove the integration config entry after the test",
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Run full sensor population tests after the other manual tests."""
    full_sensor_items = [
        item for item in items if item.path.name == "test_full_sensor_population.py"
    ]
    if full_sensor_items:
        items[:] = [item for item in items if item not in full_sensor_items]
        items.extend(full_sensor_items)


@pytest.fixture(autouse=True)
def allow_all_sockets() -> None:
    """Allow all socket connections during tests."""
    enable_socket()
    socket_allow_hosts(["localhost", HA_HOST], allow_unix_socket=True)


@pytest.fixture(scope="session")
def keep_integration(request: pytest.FixtureRequest) -> bool:
    """Fixture to determine if the integration should be kept after tests."""
    return request.config.getoption("--keep-integration")


@pytest.fixture(scope="session")
def remove_integration(request: pytest.FixtureRequest) -> bool:
    """Fixture to determine if the integration should be removed after tests."""
    return request.config.getoption("--remove-integration")


@pytest.fixture(scope="session")
def ha_token() -> str:
    """Get an access token from the Home Assistant started by scripts/develop."""
    enable_socket()
    socket_allow_hosts(["localhost", HA_HOST], allow_unix_socket=True)
    wait_for_ha()
    token = get_access_token()
    wait_for_ha(token, timeout=120)
    asyncio.run(configure_us_units(token))
    return token


@pytest.fixture(scope="session")
def configured_integration(
    ha_token: str, *, keep_integration: bool, remove_integration: bool
) -> Generator[dict]:
    """Ensure the awnet_local integration is configured for tests."""
    enable_socket()
    socket_allow_hosts(["localhost", HA_HOST], allow_unix_socket=True)
    entry = get_existing_entry(DOMAIN, ha_token)
    entry_created_in_session = False

    if not entry:
        entry = create_entry(DOMAIN, CONFIG_DATA, ha_token)
        entry_created_in_session = True

    yield entry

    if (not keep_integration and entry_created_in_session) or remove_integration:
        request_ha_json(
            f"/api/config/config_entries/entry/{entry['entry_id']}",
            token=ha_token,
            delete=True,
        )


@pytest.fixture(scope="session", autouse=True)
def awnet_update_service(configured_integration: dict, ha_token: str) -> None:
    """Ensure that the update service exists."""
    services = request_ha_json("/api/services", token=ha_token)
    integration_services = next(
        (service["services"] for service in services if service["domain"] == DOMAIN),
        None,
    )
    assert integration_services is not None
    assert "update" in integration_services, (
        f"Config entry state: {configured_integration.get('state')}; "
        f"registered {DOMAIN} services: {integration_services}"
    )
