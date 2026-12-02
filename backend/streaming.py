import asyncio
import json
from itertools import groupby

from websockets.asyncio.client import connect

from providers import ProviderError

URL = "wss://api.deepgram.com/v1/listen?model=nova-3&smart_format=true&diarize_model=latest"

def final_rows(message):
    if message.get("type") != "Results" or not message.get("is_final"):
        return []
    alternatives = message.get("channel", {}).get("alternatives", [])
    words = alternatives[0].get("words", []) if alternatives else []
    rows = []
    for speaker, items in groupby(words, key=lambda word: word.get("speaker", 0)):
        group = list(items)
        rows.append(dict(speaker=(speaker or 0) + 1, at=group[0]["start"],
                         text=" ".join(word.get("punctuated_word", word["word"]) for word in group)))
    return rows

async def relay(browser, key, persist):
    async def send_error(message):
        try:
            await browser.send_json({"type": "error", "message": message})
        except (RuntimeError, OSError):
            pass

    tasks = []
    finishing = False
    try:
        async with connect(URL, additional_headers={"Authorization": f"Token {key}"},
                           open_timeout=8, close_timeout=2, max_size=1_000_000) as provider:
            await browser.send_json({"type": "ready"})

            async def upstream():
                nonlocal finishing
                while True:
                    try:
                        packet = await asyncio.wait_for(browser.receive(), 4)
                    except TimeoutError:
                        await provider.send('{"type":"KeepAlive"}')
                        continue
                    if packet["type"] == "websocket.disconnect":
                        return False
                    if packet.get("text") == "finish":
                        finishing = True
                        await provider.send('{"type":"CloseStream"}')
                        return True
                    data = packet.get("bytes")
                    if data:
                        if len(data) > 256_000:
                            raise ProviderError("An audio frame exceeded the streaming limit.")
                        await asyncio.wait_for(provider.send(data), 5)

            async def downstream():
                async for packet in provider:
                    payload = json.loads(packet)
                    if payload.get("type") == "Error":
                        raise ProviderError("Transcription provider rejected the audio stream.")
                    if finishing and payload.get("type") == "Metadata":
                        return
                    rows = final_rows(payload)
                    if rows:
                        await browser.send_json({"type": "transcript", "segments": persist(rows)})

            sender, receiver = tasks = [asyncio.create_task(upstream()), asyncio.create_task(downstream())]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if sender in done and sender.result():
                try:
                    await asyncio.wait_for(receiver, 8)
                except TimeoutError:
                    await browser.send_json({"type": "warning",
                        "message": "Deepgram did not confirm the end of the stream. Review the transcript for any missing final words."})
                await browser.send_json({"type": "drained"})
            elif receiver in done:
                receiver.result()
                if not finishing:
                    raise ProviderError("Transcription disconnected. Reconnect the microphone to continue.")
    except ProviderError as error:
        await send_error(str(error))
    except Exception:
        await send_error("Transcription is unavailable. Reconnect the microphone to continue.")
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
