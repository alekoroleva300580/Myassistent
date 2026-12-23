import os, json, aiohttp, edge_tts
 
NOTES_FILE = "notes.json"
 
def load_notes():
    if not os.path.exists(NOTES_FILE):
        return []
    with open(NOTES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)
 
def save_note(text):
    notes = load_notes()
    notes.append(text)
    with open(NOTES_FILE, "w", encoding="utf-8") as f:
        json.dump(notes[-30:], f, ensure_ascii=False, indent=2)
 
async def send_voice_reply(session, tg_url, chat_id, text):
    clean_text = text.replace("*", "").replace("#", "")[:1500]
    communicate = edge_tts.Communicate(clean_text, "ru-RU-SvetlanaNeural")
    audio_bytes = b""
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_bytes += chunk["data"]
    form = aiohttp.FormData()
    form.add_field("chat_id", str(chat_id))
    form.add_field("voice", audio_bytes, filename="reply.mp3", content_type="audio/mpeg")
    await session.post(f"{tg_url}/sendVoice", data=form)
 
HELP_TEXT = """📌 ШПАРГАЛКА ПО КОМАНДАМ АССИСТЕНТА:
 
/post [тема] — написать пост для блога с 3 заголовками
/test [тест и баллы] — подсчёт и клинический разбор теста
/tech [запрос] — 3 техники работы с клиентом (цель, шаги, противопоказания)
/img [описание] или «Нарисуй...» — создать картинку или логотип
/say [вопрос] — получить ответ голосовым сообщением
/save [текст] — сохранить важную мысль или метафору в блокнот
/notes — посмотреть сохранённые заметки
/clear — очистить память текущего диалога
 
Также можно просто отправить фото бланка теста, скриншот, документ (.pdf, .docx, .txt) или голосовое сообщение!"""
 
