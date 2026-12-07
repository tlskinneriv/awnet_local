"""Helpers for Ambient Weather Local manual tests."""

import asyncio
import json
import os
import time
from http import HTTPStatus
from urllib.error import HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

import aiohttp

from custom_components.awnet_local.const import CONF_MAC, CONF_NAME
from tests.custom_components.awnet_local.const import TEST_MAC, TEST_NAME

HA_URL = os.getenv("HA_URL", "http://localhost:8123").rstrip("/")
HA_HOST = urlparse(HA_URL).hostname or "localhost"
USERNAME = os.getenv("HA_TEST_USER", "dev")
PASSWORD = os.getenv("HA_TEST_PASS", "devpass123")
CLIENT_ID = f"{HA_URL}/"

CONFIG_DATA = {CONF_NAME: TEST_NAME, CONF_MAC: TEST_MAC}


def request_ha_json(
    path: str,
    data: dict | None = None,
    token: str | None = None,
    *,
    form: bool = False,
    delete: bool = False,
) -> dict:
    """Request a Home Assistant API endpoint and return its JSON response."""
    headers = {}
    body = None

    method = "GET"
    if data is not None:
        method = "POST"
    if delete:
        method = "DELETE"

    if token is not None:
        headers["Authorization"] = f"Bearer {token}"

    if data is not None:
        if form:
            body = urlencode(data).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode("utf-8")
            headers["Content-Type"] = "application/json"

    url = f"{HA_URL}{path}"
    if urlparse(url).scheme.lower() not in ("http", "https"):
        msg = "URL must start with 'http:' or 'https:'"
        raise ValueError(msg)

    req = Request(url, data=body, headers=headers, method=method)  # noqa: S310
    with urlopen(req, timeout=5) as resp:  # noqa: S310
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def wait_for_ha(
    token: str | None = None,
    timeout: int = 10,
    interval: float = 1.0,
) -> None:
    """Wait for Home Assistant to become available or finish starting."""
    deadline = time.monotonic() + timeout
    last_state = "unavailable"
    while time.monotonic() < deadline:
        try:
            if token is None:
                request_ha_json("/manifest.json")
                return

            state = request_ha_json("/api/core/state", token=token)["state"]
            last_state = state
            if state == "RUNNING":
                return
        except HTTPError as err:
            if token is None:
                pass
            elif err.code not in (
                HTTPStatus.NOT_FOUND,
                HTTPStatus.SERVICE_UNAVAILABLE,
            ):
                raise
        except OSError:
            pass
        time.sleep(interval)
    msg = (
        f"Home Assistant at {HA_URL} did not become available "
        f"or reach RUNNING state within {timeout}s "
        f"(last state: {last_state}). "
        "Start it with scripts/develop and rerun these tests."
    )
    raise TimeoutError(msg)


def get_access_token() -> str:
    """Create or authenticate a development Home Assistant user."""
    try:
        steps = request_ha_json("/api/onboarding")
        if any(not step.get("done", True) for step in steps):
            res = request_ha_json(
                "/api/onboarding/users",
                {
                    "client_id": CLIENT_ID,
                    "name": "Dev User",
                    "username": USERNAME,
                    "password": PASSWORD,
                    "language": "en",
                },
            )
            auth_code = res["auth_code"]
            res = request_ha_json(
                "/auth/token",
                {
                    "grant_type": "authorization_code",
                    "code": auth_code,
                    "client_id": CLIENT_ID,
                },
                form=True,
            )
            for step in ("core_config", "analytics", "integration"):
                if step == "core_config":
                    asyncio.run(configure_us_units(res["access_token"]))
                request_ha_json(
                    f"/api/onboarding/{step}",
                    {"client_id": CLIENT_ID, "redirect_uri": CLIENT_ID},
                    token=res["access_token"],
                )
            return res["access_token"]
    except HTTPError as err:
        if err.code != HTTPStatus.NOT_FOUND:
            raise

    flow = request_ha_json(
        "/auth/login_flow",
        {
            "client_id": CLIENT_ID,
            "handler": ["homeassistant", None],
            "redirect_uri": CLIENT_ID,
        },
    )
    result = request_ha_json(
        f"/auth/login_flow/{flow['flow_id']}",
        {"client_id": CLIENT_ID, "username": USERNAME, "password": PASSWORD},
    )
    token_data = request_ha_json(
        "/auth/token",
        {
            "grant_type": "authorization_code",
            "code": result["result"],
            "client_id": CLIENT_ID,
        },
        form=True,
    )
    return token_data["access_token"]


async def configure_us_units(token: str) -> None:
    """Configure US customary units in Home Assistant."""
    parsed_url = urlparse(HA_URL)
    websocket_url = parsed_url._replace(
        scheme="wss" if parsed_url.scheme == "https" else "ws",
        path="/api/websocket",
        params="",
        query="",
        fragment="",
    ).geturl()

    async with (
        aiohttp.ClientSession() as session,
        session.ws_connect(
            websocket_url,
            timeout=aiohttp.ClientWSTimeout(ws_receive=10, ws_close=10),
        ) as websocket,
    ):
        message = await websocket.receive_json()
        if message.get("type") != "auth_required":
            msg = f"Unexpected Home Assistant WebSocket response: {message}"
            raise RuntimeError(msg)

        await websocket.send_json({"type": "auth", "access_token": token})
        message = await websocket.receive_json()
        if message.get("type") != "auth_ok":
            msg = f"Home Assistant WebSocket authentication failed: {message}"
            raise RuntimeError(msg)

        await websocket.send_json(
            {
                "id": 1,
                "type": "config/core/update",
                "country": "US",
                "currency": "USD",
                "unit_system": "us_customary",
                "update_units": True,
            }
        )
        result = await websocket.receive_json()
        if result.get("type") != "result" or not result.get("success"):
            msg = f"Could not configure US units in Home Assistant: {result}"
            raise RuntimeError(msg)


async def get_entity_registry_entries(token: str) -> list[dict]:
    """Return the Home Assistant entity registry."""
    parsed_url = urlparse(HA_URL)
    websocket_url = parsed_url._replace(
        scheme="wss" if parsed_url.scheme == "https" else "ws",
        path="/api/websocket",
        params="",
        query="",
        fragment="",
    ).geturl()

    async with (
        aiohttp.ClientSession() as session,
        session.ws_connect(
            websocket_url,
            timeout=aiohttp.ClientWSTimeout(ws_receive=10, ws_close=10),
        ) as websocket,
    ):
        message = await websocket.receive_json()
        if message.get("type") != "auth_required":
            msg = f"Unexpected Home Assistant WebSocket response: {message}"
            raise RuntimeError(msg)

        await websocket.send_json({"type": "auth", "access_token": token})
        message = await websocket.receive_json()
        if message.get("type") != "auth_ok":
            msg = f"Home Assistant WebSocket authentication failed: {message}"
            raise RuntimeError(msg)

        await websocket.send_json({"id": 1, "type": "config/entity_registry/list"})
        result = await websocket.receive_json()
        if result.get("type") != "result" or not result.get("success"):
            msg = f"Could not retrieve Home Assistant entity registry: {result}"
            raise RuntimeError(msg)
        return result["result"]


async def get_repairs_issues(token: str) -> list[dict]:
    """Return active Home Assistant repair issues."""
    parsed_url = urlparse(HA_URL)
    websocket_url = parsed_url._replace(
        scheme="wss" if parsed_url.scheme == "https" else "ws",
        path="/api/websocket",
        params="",
        query="",
        fragment="",
    ).geturl()

    async with (
        aiohttp.ClientSession() as session,
        session.ws_connect(
            websocket_url,
            timeout=aiohttp.ClientWSTimeout(ws_receive=10, ws_close=10),
        ) as websocket,
    ):
        message = await websocket.receive_json()
        if message.get("type") != "auth_required":
            msg = f"Unexpected Home Assistant WebSocket response: {message}"
            raise RuntimeError(msg)

        await websocket.send_json({"type": "auth", "access_token": token})
        message = await websocket.receive_json()
        if message.get("type") != "auth_ok":
            msg = f"Home Assistant WebSocket authentication failed: {message}"
            raise RuntimeError(msg)

        await websocket.send_json({"id": 1, "type": "repairs/list_issues"})
        result = await websocket.receive_json()
        if result.get("type") != "result" or not result.get("success"):
            msg = f"Could not retrieve Home Assistant repair issues: {result}"
            raise RuntimeError(msg)
        return result["result"]["issues"]


def get_existing_entry(domain: str, token: str) -> dict | None:
    """Return the first existing config entry for a domain."""
    entries = request_ha_json(
        "/api/config/config_entries/entry",
        token=token,
    )
    for entry in entries:
        if entry["domain"] == domain:
            return entry
    return None


def create_entry(domain: str, config_data: dict, token: str) -> dict:
    """Create a config entry through the Home Assistant config flow."""
    flow = request_ha_json(
        "/api/config/config_entries/flow",
        data={"handler": domain, "show_advanced_options": False},
        token=token,
    )

    if flow["type"] == "create_entry":
        return flow["result"]

    if flow["type"] == "abort":
        msg = f"Config flow aborted: {flow.get('reason')}"
        raise RuntimeError(msg)

    result = request_ha_json(
        f"/api/config/config_entries/flow/{flow['flow_id']}",
        data=config_data,
        token=token,
    )

    if result["type"] != "create_entry":
        msg = f"Config flow failed: {result}"
        raise RuntimeError(msg)

    return result["result"]
