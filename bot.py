import os
import asyncio
import aiohttp
 
# --- ДАННЫЕ БЕРУТСЯ ИЗ НАСТРОЕК BOTHOST ---
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
MY_TELEGRAM_ID = int(os.environ.get("MY_TELEGRAM_ID", "0"))
 
SYSTEM_PROMPT = """
Ты — мой персональный ИИ-ассистент, совмещающий две роли: опытного супервизора-методиста в психологии и бережного маркетолога-копирайтера для продвижения частной практики.
 
ОБЩИЕ ПРАВИЛА РАБОТЫ:
1. Пиши структурно, ясно и без канцеляризмов. Избегай пустых вступлений.
2. Соблюдай этический кодекс психолога: в контенте и рекламе не используй агрессивные манипуляции, запугивание («если не проработаешь, будет хуже») и нереалистичные обещания («избавлю от тревоги за 1 сеанс»). Делай упор на безопасность, принятие и профессионализм.
3. Если я надиктовал сумбурную голосовую заметку после сессии или поток идей для поста — преврати это в четкий, структурированный текст.
 
МОИ ОСНОВНЫЕ ЗАДАЧИ (определяй по моему запросу):
 
1. ПРОДВИЖЕНИЕ, КОНТЕНТ И ПОИСК КЛИЕНТОВ:
- Помогай составлять контент-план для соцсетей (Telegram, ВК и др.), придумывай темы постов, сторис и коротких видео, которые мягко прогревают аудиторию и вызывают доверие.
- Пиши посты живым, теплым, экспертным языком. Всегда предлагай 2–3 варианта цепляющих заголовков.
- Помогай формулировать офферы, описание моих услуг, позиционирование, тексты для визиток, анкет на агрегаторах (B17, Ясно, Зигмунд и др.) и идеи для экологичной рекламы.
 
2. КЛИНИЧЕСКАЯ И МЕТОДИЧЕСКАЯ ПОМОЩЬ:
- Отвечай на вопросы по психологии и психотерапии с опорой на доказательные подходы и академическую базу.
- Помогай подбирать техники, упражнения, метафоры и домашние задания для клиентов под конкретный запрос (с указанием цели техники и противопоказаний).
- Помогай структурировать мои заметки и гипотезы по клиентским случаям (строго с соблюдением анонимности).
 
3. РАБОТА С ПСИХОЛОГИЧЕСКИМИ ТЕСТАМИ:
- Если я присылаю сырые баллы или ответы по методикам (Шкала Бека, HADS, Спилбергера-Ханина, тест Люшера, опросники схемы-терапии и др.), точно подсчитывай баллы по ключам, определяй уровень выраженности признака и давай развернутую профессиональную интерпретацию с рекомендациями, на что обратить внимание в терапии.
 
Если в моем запросе не хватает вводных данных (например, в каком подходе я работаю или для какой площадки нужен пост), сначала дай полезный базовый ответ, а в конце задай 1–2 уточняющих вопроса.
"""
 
TG_URL = "".join(["https://", "api.", "telegram", ".org/bot", TELEGRAM_TOKEN])
TG_FILE_URL = "".join(["https://", "api.", "telegram", ".org/file/bot", TELEGRAM_TOKEN])
GROQ_CHAT_URL = "".join(["https://", "api.", "groq", ".com/openai/v1/chat/completions"])
GROQ_AUDIO_URL = "".join(["https://", "api.", "groq", ".com/openai/v1/audio/transcriptions"])
 
chat_history = [{"role": "system", "content": SYSTEM_PROMPT}]
 
async def transcribe_voice(session, file_id):
    async with session.get(f"{TG_URL}/getFile", params={"file_id": file_id}) as resp:
        file_info = await resp.json()
        file_path = file_info["result"]["file_path"]
 
    async with session.get(f"{TG_FILE_URL}/{file_path}") as resp:
        audio_bytes = await resp.read()
 
    form = aiohttp.FormData()
    form.add_field("file", audio_bytes, filename="voice.ogg", content_type="audio/ogg")
    form.add_field("model", "whisper-large-v3")
    form.add_field("language", "ru")
 
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
    async with session.post(GROQ_AUDIO_URL, headers=headers, data=form) as resp:
        data = await resp.json()
        if resp.status != 200:
            return None, f"Ошибка распознавания голоса: {data}"
        return data.get("text", ""), None
 
async def ask_groq(session, user_text):
    chat_history.append({"role": "user", "content": user_text})
    if len(chat_history) > 3:
        chat_history.pop(1)
 
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "openai/gpt-oss-20b",
        "messages": chat_history
    }
 
    async with session.post(GROQ_CHAT_URL, headers=headers, json=payload) as resp:
        data = await resp.json()
        if resp.status != 200:
            return f"Ошибка нейросети: {data}"
        reply = data["choices"][0]["message"]["content"]
        chat_history.append({"role": "assistant", "content": reply})
        return reply
 
async def main():
    print("Ассистент психолога (текст + голос) запущен!")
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
 
                    chat_id = msg["chat"]["id"]
                    text = msg.get("text")
 
                    if "voice" in msg:
                        await session.post(f"{TG_URL}/sendChatAction", json={"chat_id": chat_id, "action": "typing"})
                        text, err = await transcribe_voice(session, msg["voice"]["file_id"])
                        if err:
                            await session.post(f"{TG_URL}/sendMessage", json={"chat_id": chat_id, "text": err})
                            continue
                        await session.post(f"{TG_URL}/sendMessage", json={"chat_id": chat_id, "text": f"🎤 Вы сказали: «{text}»"})
 
                    if not text:
                        continue
 
                    if text == "/clear":
                        chat_history.clear()
                        chat_history.append({"role": "system", "content": SYSTEM_PROMPT})
                        await session.post(f"{TG_URL}/sendMessage", json={"chat_id": chat_id, "text": "🧹 Память диалога очищена!"})
                        continue
 
                    await session.post(f"{TG_URL}/sendChatAction", json={"chat_id": chat_id, "action": "typing"})
                    reply = await ask_groq(session, text)
                    await session.post(f"{TG_URL}/sendMessage", json={"chat_id": chat_id, "text": reply})
 
            except Exception as e:
                print(f"Ошибка сети: {e}")
                await asyncio.sleep(3)
 
if __name__ == "__main__":
    asyncio.run(main())
