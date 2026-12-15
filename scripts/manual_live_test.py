import asyncio
from session_api import Session

async def main():
    session_id = input("Session-ID des zweiten Kontos: ").strip()

    if not session_id:
        print("Keine Session-ID eingegeben.")
        return

    async with Session() as s:
        print("\nVerbinde mit Session ...")
        status = await s.get_status()
        print(f"Status: {status.net_status}")

        if not status.connected:
            status = await s.connect()

        print("\nTestnachricht:")
        message = "Hallo! Das ist ein Test unserer Session-Python-API."

        print(message)
        confirm = input("\nNachricht senden? (ja/nein): ").strip().lower()

        if confirm != "ja":
            print("Versand abgebrochen.")
            return

        result = await s.send_message(session_id, message)
        print(f"\nNachricht lokal angenommen: {result}")

        print("\nWarte 60 Sekunden auf eingehende Events ...")

        def on_event(event):
            print(f"\n[EVENT] {event.type}")
            if event.type == "message":
                print(event.raw)

        sub = await s.subscribe(on_event)

        try:
            await asyncio.sleep(60)
        finally:
            await sub.close()

        print("\nTest beendet.")

asyncio.run(main())
