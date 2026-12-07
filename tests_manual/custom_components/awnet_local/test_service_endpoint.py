"""Manual interactive tests for the update service endpoint."""

import asyncio
from datetime import UTC, datetime

from custom_components.awnet_local import (
    const_sensor as sensor_constants,
)
from custom_components.awnet_local.const import ATTR_PASSKEY, DOMAIN
from tests.custom_components.awnet_local.const import TEST_MAC
from tests_manual.custom_components.awnet_local.helpers import (
    get_entity_registry_entries,
    request_ha_json,
)


def test_service_endpoint(ha_token: str, configured_integration: dict) -> None:
    """
    Test that the service endpoint can be called.

    Tests the service endpoint and ensures that a temperature entity is created and
    updated with the correct state.
    """
    payload = {
        ATTR_PASSKEY: TEST_MAC,
        sensor_constants.TYPE_DATEUTC: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        sensor_constants.TYPE_TEMPF: 72.5,
    }
    request_ha_json(
        f"/api/services/{DOMAIN}/update",
        data=payload,
        token=ha_token,
    )

    entity_registry = asyncio.run(get_entity_registry_entries(ha_token))
    temperature_entities = [
        entity
        for entity in entity_registry
        if entity["config_entry_id"] == configured_integration["entry_id"]
        and entity["platform"] == DOMAIN
        and entity["unique_id"] == f"{TEST_MAC}_{sensor_constants.TYPE_TEMPF}"
    ]
    assert len(temperature_entities) == 1, (
        "Expected exactly one temperature entity for the configured integration, "
        f"found {len(temperature_entities)}: {temperature_entities}"
    )

    temperature_state = request_ha_json(
        f"/api/states/{temperature_entities[0]['entity_id']}",
        token=ha_token,
    )
    assert temperature_state["state"] == "72.5"
