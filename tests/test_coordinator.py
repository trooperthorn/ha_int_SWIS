"""How the SWIS coordinator reports a failed refresh."""
from __future__ import annotations

import logging
import ssl
from collections.abc import AsyncGenerator, Callable
from typing import Any
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest
from aiohttp.client_reqrep import ConnectionKey
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    UpdateFailed,
    UpdateFailedUnreachable,
)
from pytest_homeassistant.common import MockConfigEntry

from custom_components.swis.api import SwisAuthError, SwisConnectionError, SwisError
from custom_components.swis.const import DOMAIN
from custom_components.swis.coordinator import (
    INTERFACES_MAC_QUERY,
    NODES_QUERY,
    WEBSITES_QUERY,
    SwisDataUpdateCoordinator,
)

pytestmark = pytest.mark.asyncio

QUERY = "custom_components.swis.api.SwisClient.query"
COORDINATOR_LOGGER = "custom_components.swis.coordinator"

ENTRY_DATA = {
    "host": "orion.example.internal",
    "port": 17774,
    "username": "orion-ro",
    "password": "not-a-real-password",
    "verify_ssl": True,
    "web_console_url": "",
}

# The connection aiohttp would open for ENTRY_DATA.
CONNECTION_KEY = ConnectionKey(
    host="orion.example.internal",
    port=17774,
    is_ssl=True,
    ssl=True,
    proxy=None,
    proxy_auth=None,
    proxy_headers_hash=None,
)
CERTIFICATE_FAILED = (
    "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
    "self-signed certificate"
)

# One query for each place _async_update_data converts SWIS errors: the nodes
# and volumes queries, the MAC address query, and the web console query.
QUERY_SITES = [
    pytest.param(NODES_QUERY, id="nodes"),
    pytest.param(INTERFACES_MAC_QUERY, id="mac_addresses"),
    pytest.param(WEBSITES_QUERY, id="web_console"),
]

# SwisClient wraps a timeout or an aiohttp connector error in SwisConnectionError.
# aiohttp raises a failed TLS handshake or certificate check as a connector error
# too, so those arrive with an SSL error as the cause.
UNREACHABLE_CAUSES = [
    pytest.param(TimeoutError("Connection timeout to host"), id="timeout"),
    pytest.param(
        aiohttp.ClientConnectorError(
            CONNECTION_KEY, ConnectionRefusedError(111, "Connect call failed")
        ),
        id="refused",
    ),
]
TLS_CAUSES = [
    pytest.param(
        aiohttp.ClientConnectorCertificateError(
            CONNECTION_KEY, ssl.SSLCertVerificationError(1, CERTIFICATE_FAILED)
        ),
        id="aiohttp_certificate_error",
    ),
    pytest.param(
        ssl.SSLCertVerificationError(1, CERTIFICATE_FAILED),
        id="ssl_certificate_error",
    ),
]


@pytest.fixture
async def coordinator(
    hass: HomeAssistant,
) -> AsyncGenerator[SwisDataUpdateCoordinator]:
    """Set up an entry whose first refresh succeeds with no nodes."""
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA)
    entry.add_to_hass(hass)
    with patch(QUERY, AsyncMock(return_value=[])):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    yield entry.runtime_data.coordinator
    assert await hass.config_entries.async_unload(entry.entry_id)


def _fail_on(
    failing_query: str, error: Exception
) -> Callable[..., list[dict[str, Any]]]:
    """Return a query stub that raises error for one query and answers the rest."""

    def query(swql: str, **parameters: Any) -> list[dict[str, Any]]:
        if swql == failing_query:
            raise error
        return []

    return query


def _swis_connection_error(cause: Exception) -> SwisConnectionError:
    """Return the SwisConnectionError that SwisClient raises from cause."""
    error = SwisConnectionError(str(cause))
    error.__cause__ = cause
    return error


def _coordinator_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    """Return the coordinator's records at info level or above."""
    return [
        record
        for record in caplog.records
        if record.name == COORDINATOR_LOGGER and record.levelno >= logging.INFO
    ]


@pytest.mark.parametrize("failing_query", QUERY_SITES)
@pytest.mark.parametrize("cause", UNREACHABLE_CAUSES)
async def test_unreachable_server_logs_at_info(
    coordinator: SwisDataUpdateCoordinator,
    caplog: pytest.LogCaptureFixture,
    failing_query: str,
    cause: Exception,
) -> None:
    """A timeout or a refused connection reports SolarWinds as unreachable."""
    error = _swis_connection_error(cause)
    caplog.set_level(logging.INFO)
    caplog.clear()

    with patch(QUERY, AsyncMock(side_effect=_fail_on(failing_query, error))):
        await coordinator.async_refresh()

    assert isinstance(coordinator.last_exception, UpdateFailedUnreachable)
    assert coordinator.last_exception.__cause__ is error
    [record] = _coordinator_records(caplog)
    assert record.levelno == logging.INFO
    assert "is unavailable: Could not reach SolarWinds" in record.getMessage()


@pytest.mark.parametrize("failing_query", QUERY_SITES)
@pytest.mark.parametrize("cause", TLS_CAUSES)
async def test_tls_failure_stays_update_failed(
    coordinator: SwisDataUpdateCoordinator,
    caplog: pytest.LogCaptureFixture,
    failing_query: str,
    cause: Exception,
) -> None:
    """A failed certificate check means the host answered: it logs an error."""
    error = _swis_connection_error(cause)
    caplog.set_level(logging.INFO)
    caplog.clear()

    with patch(QUERY, AsyncMock(side_effect=_fail_on(failing_query, error))):
        await coordinator.async_refresh()

    assert isinstance(coordinator.last_exception, UpdateFailed)
    assert not isinstance(coordinator.last_exception, UpdateFailedUnreachable)
    assert coordinator.last_exception.__cause__ is error
    [record] = _coordinator_records(caplog)
    assert record.levelno == logging.ERROR
    assert "Could not reach SolarWinds" in record.getMessage()
    assert "CERTIFICATE_VERIFY_FAILED" in record.getMessage()


@pytest.mark.parametrize(
    ("failing_query", "error", "message"),
    [
        pytest.param(
            NODES_QUERY,
            SwisAuthError("Invalid username or password"),
            "Authentication failed",
            id="auth_nodes",
        ),
        pytest.param(
            INTERFACES_MAC_QUERY,
            SwisAuthError("Invalid username or password"),
            "Authentication failed",
            id="auth_mac_addresses",
        ),
        pytest.param(
            WEBSITES_QUERY,
            SwisAuthError("Invalid username or password"),
            "Authentication failed",
            id="auth_web_console",
        ),
        pytest.param(
            NODES_QUERY,
            SwisError("HTTP 500 from SWIS: Internal error"),
            "Error querying SolarWinds",
            id="http_error_nodes",
        ),
    ],
)
async def test_server_that_answered_stays_update_failed(
    coordinator: SwisDataUpdateCoordinator,
    caplog: pytest.LogCaptureFixture,
    failing_query: str,
    error: Exception,
    message: str,
) -> None:
    """An auth failure or an error reply stays UpdateFailed and logs an error."""
    caplog.set_level(logging.INFO)
    caplog.clear()

    with patch(QUERY, AsyncMock(side_effect=_fail_on(failing_query, error))):
        await coordinator.async_refresh()

    assert isinstance(coordinator.last_exception, UpdateFailed)
    assert not isinstance(coordinator.last_exception, UpdateFailedUnreachable)
    assert coordinator.last_exception.__cause__ is error
    [record] = _coordinator_records(caplog)
    assert record.levelno == logging.ERROR
    assert message in record.getMessage()
