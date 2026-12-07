"""Manual interactive tests for integration repair issues."""

import asyncio
from datetime import UTC, datetime

from custom_components.awnet_local import (
    const_sensor as sensor_constants,
)
from custom_components.awnet_local.const import (
    ATTR_PASSKEY,
    DOMAIN,
    ISSUE_INVALID_PASSKEY,
)
from tests.custom_components.awnet_local.const import TEST_MAC
from tests_manual.custom_components.awnet_local.helpers import (
    get_repairs_issues,
    request_ha_json,
)


def test_invalid_passkey_creates_repair_issue(ha_token: str) -> None:
    """Test that sending an invalid passkey creates a repair issue in Home Assistant."""
    request_ha_json(
        f"/api/services/{DOMAIN}/update",
        data={ATTR_PASSKEY: "not-a-mac"},
        token=ha_token,
    )

    issues = asyncio.run(get_repairs_issues(ha_token))
    invalid_passkey_issue = next(
        (
            issue
            for issue in issues
            if issue["domain"] == DOMAIN and issue["issue_id"] == ISSUE_INVALID_PASSKEY
        ),
        None,
    )
    assert invalid_passkey_issue is not None, (
        f"Repair issue {ISSUE_INVALID_PASSKEY} not found in {issues}"
    )
    assert invalid_passkey_issue["severity"] == "warning"
    assert invalid_passkey_issue["is_fixable"] is False
    assert invalid_passkey_issue["translation_key"] == ISSUE_INVALID_PASSKEY


def test_valid_passkey_removes_repair_issue(ha_token: str) -> None:
    """Test that sending a valid passkey removes the invalid passkey repair issue."""
    request_ha_json(
        f"/api/services/{DOMAIN}/update",
        data={
            ATTR_PASSKEY: TEST_MAC,
            sensor_constants.TYPE_DATEUTC: datetime.now(UTC).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            sensor_constants.TYPE_TEMPF: 72.5,
        },
        token=ha_token,
    )
    issues_after_valid_passkey = asyncio.run(get_repairs_issues(ha_token))
    assert not any(
        issue["domain"] == DOMAIN and issue["issue_id"] == ISSUE_INVALID_PASSKEY
        for issue in issues_after_valid_passkey
    )
