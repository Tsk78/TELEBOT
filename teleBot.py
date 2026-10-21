from telethon import TelegramClient
from datetime import datetime
import json

#api details
api = {"id":0, "hash":'REDACTED', "default_lastDate":datetime(2026,9,1,0,0,0,0)}

#load in messages.json
messageLog = open("messages.json","r",encoding="utf-8")
messageLog = json.load(messageLog)

client = TelegramClient('ScrapeTest1', api['id'], api['hash'])
client.start()

async def app():
    async for dialog in client.iter_dialogs():
        #checks if check exists
        idSearch = [x['id'] for x in messageLog]
        if dialog.id in idSearch:
            chatID = idSearch.index(dialog.id)
            log = messageLog[chatID]

            if log['ignore'] == True:
                continue

            offsetDate = [int(x) for x in log["messages"][-1]["dateTime"].split("/")]
            offsetDate = datetime(offsetDate[0], offsetDate[1], offsetDate[2], offsetDate[3], offsetDate[4], offsetDate[5],offsetDate[6])

        else:
            chatID = len(messageLog)
            messageLog.append({})
            log = {}

            log['id'] = dialog.id
            log['name'] = dialog.name
            log['ignore'] = False
            log['messages'] = []

            offsetDate = api['default_lastDate']

        async for message in client.iter_messages(dialog.id,None,reverse=True, offset_date=offsetDate):
            m = {}
            m['id'] = message.id

            if m['id'] in [x['id'] for x in log['messages']]:
                continue

            m['author'] = message.post_author
            m['dateTime'] = message.date.strftime("%Y/%m/%d/%H/%M/%S/%f")
            m['text'] = message.raw_text
            m['media'] = None
            m['replyID'] = message.reply_to
            
            if m['replyID'] != None:
                m['replyID'] = m['replyID'].reply_to_msg_id

            if message.media:
                m['media'] = await message.download_media(file="downloads/")

            if m['text'] == None and m['media'] == None:
                continue

            log['messages'].append(m)

        messageLog[chatID] = log

with client:
    client.loop.run_until_complete(app())

f = open("messages.json","w",encoding="utf-8")
json.dump(messageLog, f, ensure_ascii=False, indent=4)
f.close()