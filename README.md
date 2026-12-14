# Меню-бот для ВКонтакте

## Запуск
    python -m venv .venv
    .venv\Scripts\activate        # Linux/macOS: source .venv/bin/activate
    pip install -r requirements.txt
    copy .env.example .env        # Linux/macOS: cp .env.example .env
    # впишите в .env ключ доступа сообщества
    python -m bot.main

## Команды бота
- что сейчас
- сейчас готовлю [блюдо]
- мой список
- добавить [блюда]
- удалить [названия или номера]
- отмена
- пауза / возобновить
- интервал
- часовой пояс
- заново

## Сервер
См. deploy/SERVER.md

## Тесты
    python -m pytest

## Настройка сообщества
- Сообщения сообщества и возможности ботов: включены
- Ключ доступа: права на сообщения и управление
- Long Poll API: включён, событие «Входящее сообщение»
