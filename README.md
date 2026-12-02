This is a python module to connect to the Civet edging sensor by DGLab.

The `Civet` class handles connecting, disconnecting and reading pressure data from the device for you.
The device sends pressure measurements every 100ms approximately.
The `Civet` instance redirects those pressure measurements (in kPa) to a callback instance asynchroniously.
Using this library simply consists in deciding when to connect and disconnect the Civet, and write a custom `CivetCallback` instance implementing what to do with each received pressure measurement.

## Demo

The library's `__main__.py` contains a minimal demo;

> `python -m civet_ble`

It should connect to an existing Civet device, read battery then print real-time pressure reading to stdout.

## Use as a class

The *Civet* has the following methods;
- `connect()`: tries to connect to an existing device. Make sure bluetooth and your device is on
- `latch(CivetCallback)`: defines the Civet's callback function
- `get_battery_level()`: gets the battery level (0-100)
- `disconnect()`: trigger's the cleanup procedure

A *CivetCallback* has the following methods;
- `pulse(pressure)`: triggered every time the Civet receives a pressure measurement from the sensor. It receives `pressure` in kPa.
- `cleanup()`: triggered when a new callback is latched or during `Civet.quit`

Example;

```
import asyncio
from civet_ble import Civet, CivetCallback

class MyCallback(CivetCallback):
    def pulse(self, pressure: float):
        print(f"{pressure} kPa", flush=True)

async def main():
    try:
        civet = Civet()
        civet.latch(MyCallback)
        await civet.connect()
        await asyncio.Event().wait()
    finally:
        await civet.disconnect()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nTerminated normally.", flush=True)
```

## Notes

- Calls to the `CivetCallback` are asynchronious so as to prevent problems when the implemented callback takes longer than 100ms to process. The `Civet` stores the collected pressure data *in a queue of size 1 which is cleared every time a new pressure measurement is obtained from the device*. Consequently, if the callback takes longer than 100ms, the data points collected in the meanwhile may be lost. It has been decided so because the typical use of such library is to have a program react in real-time to the measurements, so having the freshest data is prioritary over having all the data
- This library has been developed on Linux. While its use of the *bleak* library for bluetooth interaction should make it work also on Windows/Mac, keep in mind that it hasn't been tested on those OSes
- This library doesn't handle the case where multiple Civet devices are reachable. The bluetooth protocol of the device doesn't seem to provide a way to distinguish between multiple devices anyway
- While the device's documentation specifies that the device can be put in "bluetooth discovery mode" by pressing its power button five times, this manipulation appeared to be unnecessary to make this library connect with the device
- If the connection stop, it has been noted that attempts to reconnect the device (for example by restarting the script) will likely fail, even if the device is turned on and off. The only procedure that seems to ensure connection is to turn the device on and off *and* to turn bluetooth on and off
