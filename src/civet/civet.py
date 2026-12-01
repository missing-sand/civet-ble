import asyncio
import sys
from bleak import BleakClient, BleakScanner
from bleak.exc import BleakBluetoothNotAvailableError
from bleak.backends.characteristic import BleakGATTCharacteristic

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
        self.client: BleakClient | None = None
        self.device: BLEDevice | None = None
        self.subscribed: bool = False
        self._cleaning_up: bool = False
        self.callback: CivetCallback = Dummy(self)
        self._pressure_queue: asyncio.Queue[float] = asyncio.Queue(maxsize=1)
        self._consumer_task: asyncio.Task[None] | None = None

    def latch(
            self,
            callback: type[CivetCallback],
            *args,
            **kwargs
    ) -> None:
        """Change the current callback instance.

        Args:
            callback: the new callback to implement (it must be a *class*, not
              an instance)
            *args: additional positional arguments for the callback
            **kwargs: additional keyword arguments for the callback
        """
        self.callback.cleanup()
        self.callback = callback(self, *args, **kwargs)

    async def connect(self) -> None:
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

            print("[Civet] Starting consumer task", flush=True)
            self._consumer_task = asyncio.create_task(
                self._process_pressure_queue()
            )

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

    async def disconnect(self) -> None:
        cleanup_task = asyncio.create_task(self.cleanup())

        try:
            await asyncio.shield(cleanup_task)
        except asyncio.CancelledError:
            await cleanup_task
            raise

    def pressure_notification_handler(
        self,
        sender: BleakGATTCharacteristic,
        data: bytearray) -> None:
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
        
        # Discard the last value of the queue if it hasn't been processed yet
        if self._pressure_queue.full():
            self._pressure_queue.get_nowait()
            self._pressure_queue.task_done()
        self._pressure_queue.put_nowait(pressure_kPa)

    async def _process_pressure_queue(self) -> None:
        while True:
            pressure_kPa = await self._pressure_queue.get()
            try:
                await self.callback.pulse(pressure_kPa)
            except Exception as exc:
                print(
                    f"[Civet] Error while processing pressure notification: {exc}",
                    file=sys.stderr,
                    flush=True
                )
            finally:
                self._pressure_queue.task_done()

    async def cleanup(self) -> None:
        if self._cleaning_up:
            return
        self._cleaning_up = True
        print("[Civet] Cleaning up...", flush=True)
        try:
            if self._consumer_task is not None:
                print("[Civet] Cancelling consumer task...", flush=True)
                self._consumer_task.cancel()
                try:
                    await self._consumer_task
                except asyncio.CancelledError:
                    pass
                self._consumer_task = None
                print("[Civet] Consummer task cancelled", flush=True)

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
