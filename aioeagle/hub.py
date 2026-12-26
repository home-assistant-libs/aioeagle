"""EAGLE-200 hub."""

from __future__ import annotations

import asyncio
import logging
import ssl as ssl_lib
from time import time
from typing import Literal
from xml.parsers.expat import ExpatError

from aiohttp import (
    ClientError,
    ClientResponseError,
    ClientSession,
    ClientTimeout,
    encode_basic_auth,
)
import xmltodict

from .electric_meter import ElectricMeter
from .errors import BadAuth
from .util import create_command, xmltodict_ensure_list

_LOGGER = logging.getLogger(__name__)

# Gateways without HTTPS may silently drop the connection. Give up early enough
# to leave time for HTTP within the caller's own timeout.
AUTO_HTTPS_TIMEOUT = 10


class EagleHub:
    """EAGLE-200 and EAGLE 3 hub."""

    def __init__(
        self,
        session: ClientSession,
        cloud_id: str,
        install_code: str,
        *,
        host: str | None = None,
        protocol: Literal["http", "https", "auto"] = "http",
        ssl: bool | ssl_lib.SSLContext | None = None,
    ) -> None:
        """Initialize hub.

        With protocol "auto", HTTPS is tried before HTTP. The first one to give a
        valid response replaces "auto" and is used for all later requests.
        """
        self.session = session
        if host is None:
            self.host = f"eagle-{cloud_id}.local"
        else:
            self.host = host
        self.cloud_id = cloud_id
        self.install_code = install_code
        self.protocol = protocol
        self.ssl = ssl
        self.devices = []
        self.auth_header = encode_basic_auth(cloud_id, install_code)
        self.next_request = time()

    async def make_request(self, command_xml: str):
        """Make a request."""
        if self.protocol != "auto":
            return await self._send(command_xml, self.protocol)

        try:
            result = await self._send(command_xml, "https", detecting=True)
            self.protocol = "https"
        except (
            ClientError,
            asyncio.TimeoutError,
            ExpatError,
            UnicodeDecodeError,
        ) as err:
            _LOGGER.debug("HTTPS failed, trying HTTP: %r", err)
            result = await self._send(command_xml, "http", detecting=True)
            self.protocol = "http"

        return result

    async def _send(self, command_xml: str, protocol: str, detecting: bool = False):
        """Send a request over the given protocol."""
        wait_time = self.next_request - time()
        if wait_time > 0:
            _LOGGER.debug("Sleeping %s", wait_time)
            await asyncio.sleep(wait_time)

        url = f"{protocol}://{self.host}/cgi-bin/post_manager"
        _LOGGER.debug("Sending to %s: %s", url, command_xml)

        post_kwargs = {
            "headers": {
                "Authorization": self.auth_header,
                "content-type": "text/xml",
            },
            "data": command_xml,
        }
        if self.ssl is not None:
            post_kwargs["ssl"] = self.ssl
        if detecting:
            # A redirect could lead to the other protocol or an unreachable address
            post_kwargs["allow_redirects"] = False
            if protocol == "https":
                post_kwargs["timeout"] = ClientTimeout(total=AUTO_HTTPS_TIMEOUT)

        async with self.session.post(url, **post_kwargs) as response:
            # Wait a second until the next request
            self.next_request = time() + 1

            if response.status == 401:
                raise BadAuth

            if detecting and response.status != 200:
                raise ClientResponseError(
                    response.request_info,
                    response.history,
                    status=response.status,
                    message=response.reason or "",
                )

            text = await response.text()
            return xmltodict.parse(text, dict_constructor=dict)

    async def get_device_list(self) -> list[ElectricMeter]:
        """Get a list of devices."""
        response = await self.make_request(create_command("device_list"))
        result = []

        for device in xmltodict_ensure_list(response["DeviceList"], "Device"):
            if device.get("ModelId") == "electric_meter":
                result.append(ElectricMeter(device, self.make_request))
            else:
                _LOGGER.debug(f"Skipping unknown device {device.get('ModelId')}")

        return result
