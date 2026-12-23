import os, io, base64, urllib.parse, asyncio, aiohttp
from pypdf import PdfReader
import docx
from addons import save_note, load_notes, send_voice_reply, HELP_TEXT
 
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
MY_TELEGRAM_ID = int(os.environ.get("MY_TELEGRAM_ID", "0"))

SYSTEM_PROMPT = """Ты — мой персональный ИИ-ассистент: опытный супервизор-методист в психологии и бережный маркетолог для продвижения частной практики.
1. Пиши структурно, без воды. Соблюдай этику психолога (без запугивания и нереалистичных обещаний).
2. Сумбурные голосовые превращай в четкий текст.
3. Помогай с контент-планом, постами для соцсетей (предлагай 2-3 заголовка), офферами и рекламой.
4. Отвечай по психологии/психотерапии с опорой на научную базу, подбирай техники и упражнения (цель, шаги, противопоказания).
5. Подсчитывай баллы и интерпретируй психологические тесты (Бека, HADS, Спилбергера-Ханина и др.) по тексту или фото бланка."""
 
TG_URL = "".join(["https://", "api.", "telegram", ".org/bot", TELEGRAM_TOKEN])
TG_FILE_URL = "".join(["https://", "api.", "telegram", ".org/file/bot", TELEGRAM_TOKEN])
GROQ_CHAT_URL = "".join(["https://", "api.", "groq", ".com/openai/v1/chat/completions"])
GROQ_AUDIO_URL = "".join(["https://", "api.", "groq", ".com/openai/v1/audio/transcriptions"])
IMG_GEN_URL = "".join(["https://", "image.", "pollinations", ".ai/prompt/"])
 
chat_history = [{"role": "system", "content": SYSTEM_PROMPT}]
 
async def download_tg_file(session, file_id):
    async with session.get(f"{TG_URL}/getFile", params={"file_id": file_id}) as resp:
        file_path = (await resp.json())["result"]["file_path"]
    async with session.get(f"{TG_FILE_URL}/{file_path}") as resp:
        return await resp.read()
 
async def transcribe_voice(session, file_id):
    audio_bytes = await download_tg_file(session, file_id)
    form = aiohttp.FormData()
    form.add_field("file", audio_bytes, filename="voice.ogg", content_type="audio/ogg")
    form.add_field("model", "whisper-large-v3")
    form.add_field("language", "ru")
    async with session.post(GROQ_AUDIO_URL, headers={"Authorization": f"Bearer {GROQ_API_KEY}"}, data=form) as resp:
        data = await resp.json()
        return (data.get("text", ""), None) if resp.status == 200 else (None, f"Ошибка голоса: {data}")
 
async def analyze_photo(session, file_id, caption):
    b64_img = base64.b64encode(await download_tg_file(session, file_id)).decode("utf-8")
    prompt = caption or "Изучи изображение. Если это бланк теста или текст — расшифруй, подсчитай баллы и дай разбор."
    payload = {
        "model": "meta-llama/llama-4-scout-17b-16e-instruct",
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": f"{SYSTEM_PROMPT}\n\nЗапрос: {prompt}"},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}}
        ]}]
    }
    async with session.post(GROQ_CHAT_URL, headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}, json=payload) as resp:
        data = await resp.json()
        return data["choices"][0]["message"]["content"] if resp.status == 200 else f"Ошибка фото: {data}"
 
def extract_doc_text(file_bytes, fname):
    f = fname.lower()
    if f.endswith(".txt"):
        return file_bytes.decode("utf-8", errors="ignore")
    if f.endswith(".pdf"):
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(file_bytes)).pages)
    if f.endswith(".docx"):
        return "\n".join(p.text for p in docx.Document(io.BytesIO(file_bytes)).paragraphs)
    return None
 
async def generate_image(session, ru_prompt):
    payload = {
        "model": "openai/gpt-oss-20b",
        "messages": [
            {"role": "system", "content": "Translate image description into a short aesthetic English prompt for AI image generator (max 15 words). Output ONLY English words without quotes."},
            {"role": "user", "content": ru_prompt}
        ]
    }
    async with session.post(GROQ_CHAT_URL, headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}, json=payload) as resp:
        data = await resp.json()
        if resp.status != 200:
            return None, f"Ошибка промпта: {data}"
        eng = data["choices"][0]["message"]["content"].strip()
 
    encoded = urllib.parse.quote(eng)
    url = "".join(["https://", "image.", "pollinations", ".ai/prompt/", encoded, "?width=1024&height=1024&model=flux&nologo=true"])
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    async with session.get(url, headers=headers, timeout=60) as img_resp:
        if img_resp.status != 200:
            return None, f"Сервис картинок временно занят ({img_resp.status}), повторите запрос через 10 секунд."
        return await img_resp.read(), None

async def ask_groq(session, user_text, save=True):
    msgs = list(chat_history) + [{"role": "user", "content": user_text}]
    payload = {"model": "openai/gpt-oss-20b", "messages": msgs}
    async with session.post(GROQ_CHAT_URL, headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}, json=payload) as resp:
        data = await resp.json()
        if resp.status != 200:
            return f"Ошибка нейросети: {data}"
        reply = data["choices"][0]["message"]["content"]
        if save:
            chat_history.extend([{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}])
            while len(chat_history) > 5:
                chat_history.pop(1)
        return reply
 
async def send_long(session, chat_id, text):
    for i in range(0, len(text), 4000):
        await session.post(f"{TG_URL}/sendMessage", json={"chat_id": chat_id, "text": text[i:i+4000]})
 
async def main():
    print("Супер-ассистент психолога запущен!")
    offset = 0
    async with aiohttp.ClientSession() as session:
        while True:
            try:
                async with session.get(f"{TG_URL}/getUpdates", params={"offset": offset, "timeout": 30}) as resp:
                    updates = await resp.json()
                for item in updates.get("result", []):
                    offset = item["update_id"] + 1
                    msg = item.get("message")
                    if not msg or msg["from"]["id"] != MY_TELEGRAM_ID:
                        continue
                    cid = msg["chat"]["id"]
 
                    if "photo" in msg:
                        await session.post(f"{TG_URL}/sendChatAction", json={"chat_id": cid, "action": "typing"})
                        reply = await analyze_photo(session, msg["photo"][-1]["file_id"], msg.get("caption", ""))
                        await send_long(session, cid, reply)
                        continue
 
                    if "document" in msg:
                        await session.post(f"{TG_URL}/sendChatAction", json={"chat_id": cid, "action": "typing"})
                        fbytes = await download_tg_file(session, msg["document"]["file_id"])
                        dtext = extract_doc_text(fbytes, msg["document"].get("file_name", ""))
                        if dtext is None:
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": "Поддерживаю форматы .txt, .pdf и .docx"})
                            continue
                        cap = msg.get("caption", "Проанализируй документ и выдели главные выводы.")
                        reply = await ask_groq(session, f"Задача: {cap}\n\nТекст:\n{dtext[:12000]}", save=False)
                        await send_long(session, cid, reply)
                        continue
 
                    text = msg.get("text")
                    if "voice" in msg:
                        await session.post(f"{TG_URL}/sendChatAction", json={"chat_id": cid, "action": "typing"})
                        text, err = await transcribe_voice(session, msg["voice"]["file_id"])
                        if err:
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": err})
                            continue
 
                    if not text:
                        continue
 
                    if text == "/clear":
                        chat_history[:] = [{"role": "system", "content": SYSTEM_PROMPT}]
                        await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": "🧹 Память очищена!"})
                        continue
                    if text in ("/help", "/start"):
                        await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": HELP_TEXT})
                        continue
                    if text.startswith("/save"):
                        note = text[5:].strip()
                        if note:
                            save_note(note)
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": "✅ Сохранено в рабочий блокнот!"})
                        continue
                    if text == "/notes":
                        notes = load_notes()
                        msg_notes = "📒 Ваши заметки:\n\n" + "\n\n".join(f"{i+1}. {n}" for i, n in enumerate(notes)) if notes else "Блокнот пуст. Используйте /save [текст]"
                        await send_long(session, cid, msg_notes)
                        continue
                    if text.startswith("/say"):
                        q = text[4:].strip()
                        if q:
                            await session.post(f"{TG_URL}/sendChatAction", json={"chat_id": cid, "action": "record_voice"})
                            reply = await ask_groq(session, q)
                            await send_voice_reply(session, TG_URL, cid, reply)
                        continue
 
                    if text.startswith("/post"):
                        t = text[5:].strip()
                        if not t:
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": "Укажите тему. Пример: /post как отличить усталость от выгорания"})
                            continue
                        text = f"Напиши теплый, этичный пост для блога психолога на тему: «{t}». Дай 3 заголовка, текст и мягкий призыв."
                    elif text.startswith("/test"):
                        t = text[5:].strip()
                        if not t:
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": "Укажите тест и баллы. Пример: /test Шкала Бека 22, HADS тревога 15"})
                            continue
                        text = f"Проведи клинический расчет и интерпретацию теста: {t}. Укажи уровень выраженности, мишени терапии и рекомендации."
                    elif text.startswith("/tech"):
                        t = text[5:].strip()
                        if not t:
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": "Опишите запрос. Пример: /tech острый приступ самокритики"})
                            continue
                        text = f"Подбери 3 психотерапевтические техники под запрос: «{t}» (цель, шаги проведения, противопоказания)."
 
                    low = text.lower().strip()
                    if low.startswith("/img") or low.startswith("нарисуй"):
                        p = text[4:].strip() if low.startswith("/img") else text[7:].strip()
                        if not p:
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": "Напишите, что нарисовать. Пример: /img логотип психолога в теплых тонах"})
                            continue
                        await session.post(f"{TG_URL}/sendChatAction", json={"chat_id": cid, "action": "upload_photo"})
                        img_bytes, err = await generate_image(session, p)
                        if err:
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": cid, "text": err})
                            continue
                        form = aiohttp.FormData()
                        form.add_field("chat_id", str(cid))
                        form.add_field("photo", img_bytes, filename="image.jpg", content_type="image/jpeg")
                        await session.post(f"{TG_URL}/sendPhoto", data=form)
                        continue
 
                    await session.post(f"{TG_URL}/sendChatAction", json={"chat_id": cid, "action": "typing"})
                    reply = await ask_groq(session, text)
                    await send_long(session, cid, reply)
            except Exception as e:
                print(f"Ошибка сети: {e}")
                await asyncio.sleep(3)
 
if __name__ == "__main__":
    asyncio.run(main())
