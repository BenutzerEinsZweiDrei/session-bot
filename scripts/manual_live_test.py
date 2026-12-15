import asyncio
from session_api import Session

async def main():
    session_id = input("Session ID of the second account: ").strip()

    if not session_id:
        print("No session ID entered.")
        return

    async with Session() as s:
        print("\nConnecting to Session ...")
        status = await s.get_status()
        print(f"Status: {status.net_status}")

        if not status.connected:
            status = await s.connect()

        print("\nTest message:")
        message = "Hello! This is a test of our Session Python API."

        print(message)
        confirm = input("\nSend the message? (yes/no): ").strip().lower()

        if confirm not in ("yes", "y"):
            print("Send cancelled.")
            return

        result = await s.send_message(session_id, message)
        print(f"\nMessage accepted locally: {result}")

        print("\nWaiting 60 seconds for incoming events ...")

        def on_event(event):
            print(f"\n[EVENT] {event.type}")
            if event.type == "message":
                print(event.raw)

        sub = await s.subscribe(on_event)

        try:
            await asyncio.sleep(60)
        finally:
            await sub.close()

        print("\nTest finished.")

asyncio.run(main())
