"""Tests for aioeagle.hub."""

from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import ClientConnectionError, ClientResponseError

from aioeagle.electric_meter import ElectricMeter
from aioeagle.errors import BadAuth
from aioeagle.hub import EagleHub


class TestEagleHub(unittest.IsolatedAsyncioTestCase):
    """Test suite for EagleHub."""

    def setUp(self):
        """Set up test fixtures."""
        self.mock_session = MagicMock()
        self.cloud_id = "abcdef"
        self.install_code = "0123456789abcdef"

    def test_default_init(self):
        """Test default initialization for Eagle-200."""
        hub = EagleHub(self.mock_session, self.cloud_id, self.install_code)

        self.assertEqual(hub.host, "eagle-abcdef.local")
        self.assertEqual(hub.protocol, "http")
        self.assertIsNone(hub.ssl)

    def test_init_with_custom_host(self):
        """Test initialization with explicit host."""
        hub = EagleHub(
            self.mock_session,
            self.cloud_id,
            self.install_code,
            host="192.168.1.50",
        )

        self.assertEqual(hub.host, "192.168.1.50")
        self.assertEqual(hub.protocol, "http")

    def test_init_for_eagle_3_https(self):
        """Test initialization for Eagle 3 with HTTPS and disabled SSL check."""
        hub = EagleHub(
            self.mock_session,
            self.cloud_id,
            self.install_code,
            host="192.168.1.51",
            protocol="https",
            ssl=False,
        )

        self.assertEqual(hub.host, "192.168.1.51")
        self.assertEqual(hub.protocol, "https")
        self.assertFalse(hub.ssl)

    async def test_make_request_http_default(self):
        """Test make_request generates correct default HTTP request."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.text.return_value = "<DeviceList><Device><ModelId>electric_meter</ModelId></Device></DeviceList>"

        mock_post_context = AsyncMock()
        mock_post_context.__aenter__.return_value = mock_response
        self.mock_session.post.return_value = mock_post_context

        hub = EagleHub(
            self.mock_session,
            self.cloud_id,
            self.install_code,
            host="192.168.1.50",
        )

        result = await hub.make_request("<Command>test</Command>")

        self.mock_session.post.assert_called_once()
        call_args, call_kwargs = self.mock_session.post.call_args

        self.assertEqual(call_args[0], "http://192.168.1.50/cgi-bin/post_manager")
        self.assertNotIn("ssl", call_kwargs)
        self.assertIn("DeviceList", result)

    async def test_make_request_https_eagle_3(self):
        """Test make_request generates correct HTTPS request with ssl=False."""
        mock_response = AsyncMock()
        mock_response.status = 200
        mock_response.text.return_value = "<DeviceList></DeviceList>"

        mock_post_context = AsyncMock()
        mock_post_context.__aenter__.return_value = mock_response
        self.mock_session.post.return_value = mock_post_context

        hub = EagleHub(
            self.mock_session,
            self.cloud_id,
            self.install_code,
            host="192.168.1.51",
            protocol="https",
            ssl=False,
        )

        result = await hub.make_request("<Command>test</Command>")

        self.mock_session.post.assert_called_once()
        call_args, call_kwargs = self.mock_session.post.call_args

        self.assertEqual(call_args[0], "https://192.168.1.51/cgi-bin/post_manager")
        self.assertIn("ssl", call_kwargs)
        self.assertFalse(call_kwargs["ssl"])
        self.assertIn("DeviceList", result)

    async def test_make_request_bad_auth(self):
        """Test make_request raises BadAuth on 401."""
        mock_response = AsyncMock()
        mock_response.status = 401

        mock_post_context = AsyncMock()
        mock_post_context.__aenter__.return_value = mock_response
        self.mock_session.post.return_value = mock_post_context

        hub = EagleHub(
            self.mock_session,
            self.cloud_id,
            self.install_code,
            host="192.168.1.50",
        )

        with self.assertRaises(BadAuth):
            await hub.make_request("<Command>test</Command>")


class TestAutoProtocol(unittest.IsolatedAsyncioTestCase):
    """Test suite for protocol="auto"."""

    HTTPS_URL = "https://192.168.1.51/cgi-bin/post_manager"
    HTTP_URL = "http://192.168.1.51/cgi-bin/post_manager"
    XML = "<DeviceList></DeviceList>"

    def setUp(self):
        """Set up a hub, and a clock that only moves when the hub sleeps."""
        self.now = 1000.0
        self.sleeps = []

        async def sleep(delay):
            self.sleeps.append(delay)
            self.now += delay

        for target, replacement in (
            ("aioeagle.hub.time", lambda: self.now),
            ("aioeagle.hub.asyncio.sleep", sleep),
        ):
            patcher = patch(target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.mock_session = MagicMock()
        self.hub = self.create_hub()

    def create_hub(self, **kwargs):
        """Create a hub that detects the protocol."""
        return EagleHub(
            self.mock_session,
            "abcdef",
            "0123456789abcdef",
            host="192.168.1.51",
            protocol="auto",
            **kwargs,
        )

    def mock_posts(self, *outcomes):
        """Set the outcome of each request: an exception or (status, body)."""
        contexts = []
        for outcome in outcomes:
            context = AsyncMock()
            context.__aexit__.return_value = None
            if isinstance(outcome, BaseException):
                context.__aenter__.side_effect = outcome
            else:
                response = AsyncMock()
                response.status, body = outcome
                if isinstance(body, BaseException):
                    response.text.side_effect = body
                else:
                    response.text.return_value = body
                context.__aenter__.return_value = response
            contexts.append(context)
        self.mock_session.post.side_effect = contexts

    def requested_urls(self):
        """Return the requested URLs in order."""
        return [call.args[0] for call in self.mock_session.post.call_args_list]

    async def test_https_works(self):
        """Test HTTPS is kept and HTTP is never tried."""
        self.mock_posts((200, self.XML), (200, self.XML))

        self.assertIn("DeviceList", await self.hub.make_request("<Command/>"))
        self.assertEqual(self.hub.protocol, "https")
        await self.hub.make_request("<Command/>")

        self.assertEqual(self.requested_urls(), [self.HTTPS_URL] * 2)
        first, second = self.mock_session.post.call_args_list
        self.assertEqual(first.kwargs["timeout"].total, 10)
        self.assertNotIn("timeout", second.kwargs)

    async def test_falls_back_to_http(self):
        """Test each reason for falling back, and that HTTP is then kept."""
        for name, outcome, sleeps in (
            ("connection error", ClientConnectionError(), []),
            ("timeout", asyncio.TimeoutError(), []),
            ("timeout reading body", (200, asyncio.TimeoutError()), [1]),
            ("redirect", (302, ""), [1]),
            ("not found", (404, self.XML), [1]),
            ("server error", (500, self.XML), [1]),
            ("not XML", (200, "Not Found"), [1]),
            ("empty body", (200, ""), [1]),
            (
                "undecodable body",
                (200, UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid")),
                [1],
            ),
        ):
            with self.subTest(name):
                self.mock_session.reset_mock()
                self.sleeps.clear()
                self.hub = self.create_hub()
                self.mock_posts(outcome, (200, self.XML), (200, self.XML))

                result = await self.hub.make_request("<Command/>")

                self.assertIn("DeviceList", result)
                self.assertEqual(self.requested_urls(), [self.HTTPS_URL, self.HTTP_URL])
                # The gap is only needed if the gateway responded over HTTPS
                self.assertEqual(self.sleeps, sleeps)
                self.assertEqual(self.hub.protocol, "http")
                for call in self.mock_session.post.call_args_list:
                    self.assertFalse(call.kwargs["allow_redirects"])
                self.assertNotIn("timeout", call.kwargs)

                await self.hub.make_request("<Command/>")
                self.assertEqual(self.requested_urls()[2:], [self.HTTP_URL])

    async def test_https_bad_auth(self):
        """Test a 401 over HTTPS does not fall back."""
        self.mock_posts((401, ""))

        with self.assertRaises(BadAuth):
            await self.hub.make_request("<Command/>")

        self.assertEqual(self.requested_urls(), [self.HTTPS_URL])

    async def test_both_fail(self):
        """Test the HTTP error is raised and the next call starts over."""
        http_error = ClientConnectionError("http")
        self.mock_posts(
            ClientConnectionError("https"),
            http_error,
            ClientConnectionError("https"),
            (500, self.XML),
            (200, self.XML),
        )

        with self.assertRaises(ClientConnectionError) as raised:
            await self.hub.make_request("<Command/>")
        self.assertIs(raised.exception, http_error)

        with self.assertRaises(ClientResponseError) as raised:
            await self.hub.make_request("<Command/>")
        self.assertEqual(raised.exception.status, 500)

        self.assertEqual(self.hub.protocol, "auto")
        await self.hub.make_request("<Command/>")

        self.assertEqual(
            self.requested_urls(),
            [self.HTTPS_URL, self.HTTP_URL] * 2 + [self.HTTPS_URL],
        )

    async def test_cancellation_is_not_caught(self):
        """Test the caller's own timeout does not trigger the fallback."""
        self.mock_posts(asyncio.CancelledError())

        with self.assertRaises(asyncio.CancelledError):
            await self.hub.make_request("<Command/>")

        self.assertEqual(self.requested_urls(), [self.HTTPS_URL])
        self.assertEqual(self.hub.protocol, "auto")

    async def test_ssl_is_left_to_the_caller(self):
        """Test ssl is only passed on when given."""
        for kwargs in ({}, {"ssl": False}):
            with self.subTest(kwargs):
                self.mock_session.reset_mock()
                self.hub = self.create_hub(**kwargs)
                self.mock_posts((200, self.XML))

                await self.hub.make_request("<Command/>")

                call_kwargs = self.mock_session.post.call_args.kwargs
                self.assertEqual("ssl" in call_kwargs, "ssl" in kwargs)
                self.assertEqual(call_kwargs.get("ssl"), kwargs.get("ssl"))

    async def test_electric_meter(self):
        """Test a meter shares the protocol its hub detected."""
        query = (
            "<Device><DeviceDetails/><Components><Component><Variables>"
            "<Variable><Name>a</Name></Variable><Variable><Name>b</Name></Variable>"
            "</Variables></Component></Components></Device>"
        )
        self.mock_posts(ClientConnectionError(), (200, query), (200, query))
        meter = ElectricMeter.create_instance(self.hub, "0x00")

        self.assertEqual(set(await meter.get_device_query()), {"a", "b"})
        meter.details = {"HardwareAddress": "0x00"}
        await meter.get_device_query()

        self.assertEqual(self.requested_urls(), [self.HTTPS_URL] + [self.HTTP_URL] * 2)


if __name__ == "__main__":
    unittest.main()
