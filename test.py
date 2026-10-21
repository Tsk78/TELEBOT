import json
from datetime import datetime, timezone
from telethon import TelegramClient

API_ID = 0
          
API_HASH = 'REDACTED' 

client = TelegramClient('user_session', API_ID, API_HASH)

async def export_chats_from_date(start_date: datetime, limit_per_chat=100):
    data = {"chats": []}

    async for dialog in client.iter_dialogs():
        if dialog.is_user or dialog.is_group:
            chat_info = {
                "chat_id": dialog.id,
                "name": dialog.name,
                "type": "private" if dialog.is_user else "group",
                "messages": []
            }
            
            # offset_date: starts looking at this point
            # reverse=True: moves forward in time (oldest to newest) from the offset_date
            async for message in client.iter_messages(
                dialog.id, 
                offset_date=start_date, 
                reverse=True, 
                limit=limit_per_chat
            ):
                if message.text:
                    chat_info["messages"].append({
                        "message_id": message.id,
                        "sender_id": message.sender_id,
                        "date": message.date.isoformat(),
                        "text": message.text
                    })
            
            # Only add the chat to JSON if it actually contains messages after that date
            if chat_info["messages"]:
                data["chats"].append(chat_info)

    with open('telegram_history_filtered.json', 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=4)
    print("Export complete!")

async def main():
    await client.start()
    
    # Define your specific start date (Year, Month, Day, Hour, Minute)
    # Important: Telegram expects UTC timezone-aware datetimes
    target_date = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc) 
    
    print(f"Fetching messages starting from: {target_date}")
    await export_chats_from_date(start_date=target_date, limit_per_chat=100)

with client:
    client.loop.run_until_complete(main())
