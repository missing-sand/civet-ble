import asyncio
from civet_ble import Civet
from .callback import PrintToStdout

async def main():
    civet = Civet()
    civet.latch(PrintToStdout)

    try:
        await civet.connect()
        battery_level = await civet.get_battery_level()
        print(f"Battery: {battery_level}%", flush=True)
        print("Civet is running. Press Ctrl-c to quit", flush=True)
        await asyncio.Event().wait()

    finally:
        await civet.disconnect()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nTerminated normally.", flush=True)
