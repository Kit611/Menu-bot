"""Связка с ВК: получает сообщения, скачивает файлы, отправляет ответы."""
import truststore

# Проверять сертификаты средствами операционной системы.
# Вызывать до импорта aiohttp: он создаёт SSL-контекст при загрузке.
truststore.inject_into_ssl()

import aiohttp
from vkbottle.bot import Bot, Message

from bot import config
from bot.db import Database
from bot.dialog import handle_message
from bot.keyboard import build_keyboard
from bot.parser import SUPPORTED_EXTENSIONS
from bot.sender import run_sender

MAX_FILE_SIZE = 1024 * 1024  # 1 МБ
MAX_MESSAGE_LENGTH = 4000  # ВК не принимает сообщения длиннее 4096 символов


async def download(url: str) -> bytes:
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url) as response:
            response.raise_for_status()
            return await response.read()


def split_message(text: str) -> list[str]:
    """Делит длинный ответ на части по границам строк."""
    parts = [""]
    for line in text.split("\n"):
        if parts[-1] and len(parts[-1]) + len(line) + 1 > MAX_MESSAGE_LENGTH:
            parts.append(line)
        else:
            parts[-1] = f"{parts[-1]}\n{line}" if parts[-1] else line
    return parts


def create_bot(token: str, db: Database) -> Bot:
    bot = Bot(token=token)

    @bot.on.private_message()
    async def on_message(message: Message):
        file = None
        docs = message.get_doc_attachments()
        if docs:
            doc = docs[0]
            ext = doc.ext.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                await message.answer("Поддерживаются только файлы .txt и .xlsx.")
                return
            if doc.size > MAX_FILE_SIZE:
                await message.answer("Файл слишком большой, максимум 1 МБ.")
                return
            try:
                file = (await download(doc.url), ext)
            except (aiohttp.ClientError, TimeoutError):
                await message.answer("Не получилось скачать файл, пришлите ещё раз.")
                return

        reply = handle_message(db, message.from_id, message.text, file)
        keyboard = build_keyboard(
            db.get_state(message.from_id),
            has_dishes=bool(db.get_dishes(message.from_id)),
            has_schedule=db.has_schedule(message.from_id),
            paused=bool(db.get_user(message.from_id)["paused"]),
        )
        for part in split_message(reply):
            await message.answer(part, keyboard=keyboard)

    return bot


def main() -> None:
    if not config.VK_TOKEN:
        raise SystemExit("Не задан VK_TOKEN. Скопируйте .env.example в .env.")
    db = Database(config.DB_PATH)
    bot = create_bot(config.VK_TOKEN, db)

    async def send(user_id: int, text: str) -> None:
        await bot.api.messages.send(user_id=user_id, message=text, random_id=0)

    bot.startup_tasks.append(run_sender(db, send))  # рассылка работает вместе с ботом
    bot.run()


if __name__ == "__main__":
    main()
