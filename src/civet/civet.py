import asyncio
import sys
from bleak import BleakClient, BleakScanner
from bleak.exc import BleakBluetoothNotAvailableError

from .exceptions import CivetError, CivetNotFoundError
from .callback import CivetCallback, Dummy

class Civet:
    DEVICE_NAME = "47L124000"
    SERVICE_UUID = "0000180c-0000-1000-8000-00805f9b34fb"
    WRITE_UUID = "0000150a-0000-1000-8000-00805f9b34fb"
    NOTIFY_UUID = "0000150b-0000-1000-8000-00805f9b34fb"
    BATTERY_SERVICE_UUID = "0000180a-0000-1000-8000-00805f9b34fb"
    BATTERY_UUID = "00001500-0000-1000-8000-00805f9b34fb"
    SCAN_TIMEOUT = 10
    # Delay between two pressure notifications by the Civet, in seconds
    # Based on the Civet's bluetooth protocol
    NOTIFICATION_PERIOD = 0.1

    # Pressure reporting commands
    START_PRESSURE_REPORTING = bytes.fromhex(
        "5001D0" + "00" * 14
    )
    STOP_PRESSURE_REPORTING = bytes.fromhex(
        "500100" + "00" * 14
    )

    def __init__(self):
        self.client = None
        self.device = None
        self.subscribed = False
        self._cleaning_up = False
        self.callback = Dummy(self)

    def latch(self, callback: CivetCallback):
        self.callback.cleanup()
        self.callback = callback(self)

    async def connect(self):
        print(f"[Civet] Searching for device (timeout = {self.SCAN_TIMEOUT}s)...",
              flush=True)
        try:
            # Search for the device.
            self.device = await BleakScanner.find_device_by_name(
                self.DEVICE_NAME,
                timeout=self.SCAN_TIMEOUT,
            )
        except BleakBluetoothNotAvailableError:
            print(
                "ERROR: Bluetooth is not enabled or available. "
                "Please enable Bluetooth and try again.",
                file=sys.stderr,
            )
            raise SystemExit(1)

        if self.device is None:
            raise CivetNotFoundError(
                f"Civet device '{self.DEVICE_NAME}' not found. "
            )
        print("[Civet] Device found", flush=True)
        try:
            print("[Civet] Connecting device...", flush=True)
            self.client = BleakClient(self.device)
            await self.client.connect()
            print("[Civet] Device connected", flush=True)

            print("[Civet] Subscribing to pressure notification...", flush=True)
            await self.client.start_notify(
                self.NOTIFY_UUID,
                self.pressure_notification_handler
            )
            self.subscribed = True
            print("[Civet] Subscription successful")

            # Start pressure reporting
            print("[Civet] Start pressure reporting...", flush=True)
            await self.client.write_gatt_char(
                self.WRITE_UUID,
                self.START_PRESSURE_REPORTING,
                response=False,
            )
            print("[Civet] Pressure reporting started", flush=True)
        except Exception:
            # Ensure partially initialized connections are cleaned up.
            print("[Civet] An error occured during initialization", flush=True)
            await self.cleanup()
            raise

    async def quit(self):
        cleanup_task = asyncio.create_task(self.cleanup())

        try:
            await asyncio.shield(cleanup_task)
        except asyncio.CancelledError:
            await cleanup_task
            raise

    def pressure_notification_handler(self, sender, data: bytearray):
        # Pressure messages start with 0xD0
        if len(data) != 17 or data[0] != 0xD0:
            return

        # Pressure value is on bytes 8 and 9
        raw_pressure = int.from_bytes(
            data[8:10],
            byteorder="little",
            signed=True
        )
        pressure_kPa = raw_pressure / 100.0
        try:
            self.callback.pulse(pressure_kPa)
        except Exception as exc:
            print(
                f"[Civet] Error while processing pressure notification: {exc}",
                file=sys.stderr,
                flush=True
            )

    async def cleanup(self):
        if self._cleaning_up:
            return
        self._cleaning_up = True
        print("[Civet] Cleaning up...", flush=True)
        try:
            client = self.client
            print("[Civet] Stopping callback...", flush=True)
            self.callback.cleanup()
            print("[Civet] Callback stopped", flush=True)
            if client is not None:
                if client.is_connected:
                    print("[Civet] Stopping pressure reporting...", flush=True)
                    try:
                        await client.write_gatt_char(
                            self.WRITE_UUID,
                            self.STOP_PRESSURE_REPORTING,
                            response=True,
                        )
                    except Exception as exc:
                        print(
                            f"[Civet] Warning: Could not stop pressure reporting: {exc}",
                            file=sys.stderr,
                            flush=True
                        )
                    print("[Civet] Pressure reporting stopped", flush=True)

                    # Unsubscribe
                    if self.subscribed:
                        print("[Civet] Disabling notifications...", flush=True)
                        try:
                            await client.stop_notify(self.NOTIFY_UUID)
                        except Exception as exc:
                            print(
                                f"Warning: Could not stop notifications: {exc}",
                                file=sys.stderr,
                                flush=True,
                            )
                    # Disconnect,
                    # whether previous operations succeeded or not
                    try:
                        if client.is_connected:
                            print(f"[Civet] Disconnecting...", flush=True)
                            await client.disconnect()
                    except Exception as exc:
                        print(
                            f"[Civet] Warning: could not disconnect: {exc}",
                            file=sys.stderr,
                            flush=True
                        )
        finally:
            self.client = None
            self.subscribed = False
        self._cleaning_up = False
        print("[Civet] Cleanup complete", flush=True)

    async def get_battery_level(self) -> int:
        """Read battery level

        Returns:
            battery level (0-100)
        """
        if not self.client:
            raise CivetError("get_battery_level called while device not connected")

        data = await self.client.read_gatt_char(self.BATTERY_UUID)

        if not data:
            raise CivetError("Empty battery characteristic response.")

        return int(data[0])
