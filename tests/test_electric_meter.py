"""Tests for aioeagle.electric_meter."""

from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock

import xmltodict

from aioeagle.electric_meter import ElectricMeter
from aioeagle.hub import EagleHub


class TestElectricMeter(unittest.IsolatedAsyncioTestCase):
    """Test suite for ElectricMeter."""

    def test_create_instance_without_connection_status(self) -> None:
        """Test create_instance handles missing ConnectionStatus safely."""
        hub = MagicMock()
        hub.make_request = AsyncMock()
        meter = ElectricMeter.create_instance(hub, "0x0013500500123456")

        self.assertEqual(meter.hardware_address, "0x0013500500123456")
        self.assertIsNone(meter.connection_status)
        self.assertFalse(meter.is_connected)

    async def test_empty_device_xml_response(self) -> None:
        """Test get_device_details and get_device_query when EAGLE-3 returns empty <Device></Device>."""
        parsed_empty = xmltodict.parse("<Device></Device>", dict_constructor=dict)
        make_request = AsyncMock(return_value=parsed_empty)
        meter = ElectricMeter(
            {"HardwareAddress": "0x0013500500123456"},
            make_request,
        )

        details = await meter.get_device_details()
        self.assertEqual(details, [])

        query = await meter.get_device_query()
        self.assertEqual(query, {})
        self.assertEqual(meter.hardware_address, "0x0013500500123456")

    async def test_device_query_without_components(self) -> None:
        """Test get_device_query updates DeviceDetails and returns empty dict when Components is omitted."""
        parsed = xmltodict.parse(
            "<Device>"
            "<DeviceDetails>"
            "<HardwareAddress>0x0013500500123456</HardwareAddress>"
            "<ConnectionStatus>Connecting</ConnectionStatus>"
            "</DeviceDetails>"
            "</Device>",
            dict_constructor=dict,
        )
        make_request = AsyncMock(return_value=parsed)
        meter = ElectricMeter(
            {"HardwareAddress": "0x0013500500123456"},
            make_request,
        )

        query = await meter.get_device_query()
        self.assertEqual(query, {})
        self.assertEqual(meter.connection_status, "Connecting")
        self.assertFalse(meter.is_connected)

    async def test_device_query_single_and_multiple_variables(self) -> None:
        """Test get_device_query handles both single Variable dict and multiple Variable list."""
        single_var_xml = (
            "<Device>"
            "<DeviceDetails>"
            "<HardwareAddress>0x0013500500123456</HardwareAddress>"
            "<ConnectionStatus>Connected</ConnectionStatus>"
            "</DeviceDetails>"
            "<Components>"
            "<Component>"
            "<Name>Main</Name>"
            "<Variables>"
            "<Variable><Name>zigbee:InstantaneousDemand</Name><Value>1.234</Value></Variable>"
            "</Variables>"
            "</Component>"
            "</Components>"
            "</Device>"
        )
        make_request = AsyncMock(
            return_value=xmltodict.parse(single_var_xml, dict_constructor=dict)
        )
        meter = ElectricMeter(
            {"HardwareAddress": "0x0013500500123456"},
            make_request,
        )

        result = await meter.get_device_query(["zigbee:InstantaneousDemand"])
        self.assertTrue(meter.is_connected)
        self.assertEqual(
            result["zigbee:InstantaneousDemand"]["Value"],
            "1.234",
        )

    async def test_device_query_partial_variables(self) -> None:
        """Test get_device_query with empty elements and missing Name or Value."""
        parsed = xmltodict.parse(
            "<Device><DeviceDetails/><Components><Component/><Component><Variables>"
            "<Variable/>"
            "<Variable><Value>1</Value></Variable>"
            "<Variable><Name>no_value</Name></Variable>"
            "<Variable><Name>complete</Name><Value>2</Value></Variable>"
            "</Variables></Component></Components></Device>",
            dict_constructor=dict,
        )
        meter = ElectricMeter(
            {"HardwareAddress": "0x0013500500123456"},
            AsyncMock(return_value=parsed),
        )

        result = await meter.get_device_query()

        self.assertEqual(
            {name: variable["Value"] for name, variable in result.items()},
            {"no_value": None, "complete": "2"},
        )

    async def test_device_list_with_empty_device(self) -> None:
        """Test get_device_list skips empty Device elements."""
        meter_xml = (
            "<Device><HardwareAddress>0x01</HardwareAddress>"
            "<ModelId>electric_meter</ModelId></Device>"
        )
        for devices, addresses in (
            ("", []),
            ("<Device/>", []),
            ("<Device><Name>No model</Name></Device>", []),
            (f"<Device/>{meter_xml}", ["0x01"]),
        ):
            with self.subTest(devices):
                hub = EagleHub(MagicMock(), "abcdef", "0123456789abcdef")
                hub.make_request = AsyncMock(
                    return_value=xmltodict.parse(
                        f"<DeviceList>{devices}</DeviceList>", dict_constructor=dict
                    )
                )

                meters = await hub.get_device_list()

                self.assertEqual([m.hardware_address for m in meters], addresses)


if __name__ == "__main__":
    unittest.main()
