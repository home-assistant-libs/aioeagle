# Aioeagle

## Asynchronous library to control Rainforest EAGLE-200 and EAGLE 3

Requires Python 3.8+ and uses asyncio and aiohttp.

```python
import asyncio
from pprint import pprint

import aiohttp
from aioeagle import EagleHub


CLOUD_ID = "123456"
INSTALL_CODE = "abcdefghijklmn"


async def main():
    async with aiohttp.ClientSession() as session:
        await run(session)


async def run(websession):
    hub = EagleHub(websession, CLOUD_ID, INSTALL_CODE)
    devices = await hub.get_device_list()

    if len(devices) == 0:
        print("No devices found")
        return

    device = devices[0]

    pprint(device.details)
    print()
    pprint(await device.get_device_query(device.ENERGY_AND_POWER_VARIABLES))


asyncio.run(main())
```

## EAGLE 3

The EAGLE 3 can require HTTPS and uses a self-signed certificate. Pass `protocol="https"` and `ssl=False` to connect to it. Use `protocol="auto"` if you do not know which protocol the gateway supports: the hub tries HTTPS first, then HTTP.

```python
hub = EagleHub(websession, CLOUD_ID, INSTALL_CODE, protocol="auto", ssl=False)
```

## Testing locally

```bash
python3 example.py <cloud_id> <install_code> [ip_address] [--https]
```

## Timeouts

Aioeagle does not specify any timeouts for any requests, except that `protocol="auto"` gives HTTPS 10 seconds before trying HTTP, so allow more than that in total. You will need to specify them in your own code. We recommend the `async_timeout` package:

```python
import async_timeout

with async_timeout.timeout(10):
    devices = await hub.get_device_list()
```

## Contribution guidelines

Object hierarchy and property/method names should match the EAGLE-200 API.
