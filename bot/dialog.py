"""Логика диалога. Ничего не знает про ВК, поэтому легко тестируется."""
from datetime import datetime, timedelta, timezone
from difflib import get_close_matches

from bot.cooking import match_dishes, parse_cooking
from bot.db import (
    ADDING,
    ASK_TIME,
    ASK_TIMEZONE,
    CONFIRM_COOKING,
    COOKING,
    DELETING,
    READY,
    WAITING_INTERVAL,
    WAITING_LIST,
    Database,
)
from bot.parser import MAX_DISHES, ListError, dish_key, parse_file, parse_text
from bot.schedule import (
    MOSCOW_OFFSET,
    describe_interval,
    first_send_at,
    offset_from_local_time,
    parse_interval,
    parse_time,
)

START_WORDS = {"начать", "start", "/start", "заново"}
ADD_WORDS = {"добавить", "добавь"}
DELETE_WORDS = {"удалить", "удали"}
LIST_WORDS = {"список", "мой список"}
PAUSE_WORDS = {"пауза", "приостановить", "поставить на паузу"}
RESUME_WORDS = {"возобновить", "продолжить", "снять с паузы"}
CURRENT_WORDS = {"что сейчас", "что сейчас?"}
INTERVAL_WORDS = {"интервал", "изменить интервал"}
TIMEZONE_WORDS = {"часовой пояс"}
MOSCOW_WORDS = {"время по москве", "по москве"}
CANCEL_WORD = "отмена"
MIN_DISHES = 2
PREVIEW_SIZE = 20

ASK_LIST = (
    "Пришлите список блюд одним сообщением (через запятую или каждое с новой строки) "
    "или файлом .txt / .xlsx (одно блюдо на строку, в таблице беру первый столбец)."
)
ASK_ADD = "Что добавить? Напишите блюда или пришлите файл. «Отмена» — ничего не менять."
ASK_DELETE = "Что удалить? Напишите названия или номера из списка. «Отмена» — ничего не менять."
ASK_COOKING = "Что готовите? Напишите название блюда."
ASK_DAYS = "Как часто присылать блюдо? Нажмите кнопку или напишите число дней (от 1 до 30)."
ASK_SEND_TIME = "Во сколько присылать? Нажмите кнопку или напишите время, например 18:30."
ASK_ZONE = "Сколько у вас сейчас времени? Напишите, например, 15:20, или нажмите «Время по Москве»."
HELP = "Команды: «что сейчас», «сейчас готовлю», «пауза», «мой список», «добавить», «удалить», «интервал», «часовой пояс», «заново»."


def handle_message(
    db: Database,
    user_id: int,
    text: str,
    file: tuple[bytes, str] | None = None,
    now: datetime | None = None,
) -> str:
    """Принимает сообщение пользователя и возвращает ответ бота.

    file — пара (содержимое, расширение), если прислан документ.
    """
    now = now or datetime.now(timezone.utc)
    state = db.get_state(user_id)
    command = text.strip().lower()

    if state is None or (file is None and command in START_WORDS):
        db.set_state(user_id, WAITING_LIST)
        return "Привет! Я буду подсказывать, что приготовить.\n" + ASK_LIST

    if command == CANCEL_WORD and db.get_dishes(user_id):
        return _go_home(db, user_id, "Отменил.")

    if state == WAITING_LIST:
        return _receive_list(db, user_id, text, file)

    if command in LIST_WORDS:
        return _go_home(db, user_id, _format_list(db.get_dishes(user_id)))
    if command in CURRENT_WORDS:
        return _go_home(db, user_id, _current(db, user_id))
    if command in PAUSE_WORDS:
        return _pause(db, user_id)
    if command in RESUME_WORDS:
        return _resume(db, user_id, now)
    if command in INTERVAL_WORDS:
        db.set_state(user_id, WAITING_INTERVAL)
        return ASK_DAYS
    if command in TIMEZONE_WORDS:
        user = db.get_user(user_id)
        if user["next_send_at"] is None:
            return _go_home(db, user_id, "Сначала настроим расписание.")
        db.update_user(user_id, draft_days=user["interval_days"], draft_time=user["send_time"])
        db.set_state(user_id, ASK_TIMEZONE)
        return ASK_ZONE

    cooking = parse_cooking(text)
    if cooking is not None:
        if cooking:
            return _cooking(db, user_id, cooking)
        db.set_state(user_id, COOKING)
        return ASK_COOKING

    # «добавить борщ, плов» — сразу; просто «добавить» — сначала спросим
    word, _, rest = text.strip().replace("\n", " \n", 1).partition(" ")
    word = word.lower().rstrip(":")
    if word in ADD_WORDS:
        return _command(db, user_id, ADDING, ASK_ADD, _add, rest, file)
    if word in DELETE_WORDS:
        return _command(db, user_id, DELETING, ASK_DELETE, _delete, rest, file)

    if state == CONFIRM_COOKING and command in ("да", "нет"):
        name = db.get_user(user_id)["draft_dish"]
        if command == "да" and name in db.get_dishes(user_id):
            return _apply_cooking(db, user_id, [name])
        return _apply_cooking(db, user_id, [])
    if state in (COOKING, CONFIRM_COOKING):
        return _cooking(db, user_id, text)
    if state == ADDING:
        return _add(db, user_id, text, file)
    if state == DELETING:
        return _delete(db, user_id, text, file)

    if state == WAITING_INTERVAL:
        return _receive_interval(db, user_id, command)
    if state == ASK_TIME:
        return _receive_time(db, user_id, command, now)
    if state == ASK_TIMEZONE:
        return _receive_timezone(db, user_id, command, now)

    return HELP


def _pause(db, user_id) -> str:
    if not db.has_schedule(user_id):
        return _go_home(db, user_id, "Сначала настроим расписание.")
    if db.get_user(user_id)["paused"]:
        return _go_home(db, user_id, "Рассылка уже на паузе. Нажмите «Возобновить», когда захотите продолжить.")
    db.update_user(user_id, paused=1)
    return _go_home(db, user_id, "Поставил рассылку на паузу. Блюда приходить не будут, пока вы не нажмёте «Возобновить».")


def _resume(db, user_id, now) -> str:
    user = db.get_user(user_id)
    if not user["paused"]:
        return _go_home(db, user_id, "Рассылка и так работает.")
    # время считаем заново: пропущенные за паузу выдачи не копятся
    send_at = first_send_at(user["send_time"], user["utc_offset"], now)
    db.update_user(user_id, paused=0, next_send_at=send_at.isoformat())
    local = send_at + timedelta(minutes=user["utc_offset"])
    return _go_home(db, user_id, f"Рассылка возобновлена. Следующая выдача — {local:%d.%m в %H:%M}.")


def _current(db, user_id) -> str:
    name = db.get_current_dish(user_id)
    if name:
        return f"Сейчас в очереди: {name}"
    user = db.get_user(user_id)
    if user["next_send_at"] is None:
        return "Блюд ещё не было: сначала настроим расписание."
    if user["paused"]:
        return "Пока ничего не выбрано. Рассылка на паузе."
    local = datetime.fromisoformat(user["next_send_at"]) + timedelta(minutes=user["utc_offset"])
    return f"Пока ничего не выбрано. Следующая выдача — {local:%d.%m в %H:%M}."


def _cooking(db, user_id, text) -> str:
    if not text.strip():
        db.set_state(user_id, COOKING)
        return ASK_COOKING
    try:
        found, similar = match_dishes(text, db.get_dishes(user_id))
    except ListError as error:
        return f"{error}\n{ASK_COOKING}"
    if similar:
        db.update_user(user_id, draft_dish=similar)
        db.set_state(user_id, CONFIRM_COOKING)
        return f"Вы имели в виду «{similar}»?"
    return _apply_cooking(db, user_id, found)


def _apply_cooking(db, user_id, names: list[str]) -> str:
    current = db.get_current_dish(user_id)
    postponed = db.mark_cooking(user_id, names)
    answer = []
    moved = [name for name in names if name != current]
    if current in names:
        answer.append(f"Отлично, «{current}» — как и предлагал.")
    if moved:
        answer.append(f"Перенёс в конец очереди: {', '.join(moved)}.")
    if not names:
        answer.append("Такого блюда в списке нет, приятной готовки!")
    if postponed:
        answer.append(f"«{postponed}» предложу в другой раз.")
    return _go_home(db, user_id, "\n".join(answer))


def _go_home(db, user_id, message: str) -> str:
    """Возврат в обычный режим. Без расписания сразу просим его настроить."""
    if db.has_schedule(user_id):
        db.set_state(user_id, READY)
        return message
    db.set_state(user_id, WAITING_INTERVAL)
    return f"{message}\n\n{ASK_DAYS}"


def _receive_interval(db, user_id, text) -> str:
    days = parse_interval(text)
    if days is None:
        return "Не понял интервал.\n" + ASK_DAYS
    db.update_user(user_id, draft_days=days)
    db.set_state(user_id, ASK_TIME)
    return ASK_SEND_TIME


def _receive_time(db, user_id, text, now) -> str:
    value = parse_time(text)
    if value is None:
        return "Не понял время.\n" + ASK_SEND_TIME
    db.update_user(user_id, draft_time=f"{value[0]:02}:{value[1]:02}")
    offset = db.get_user(user_id)["utc_offset"]
    if offset is None:
        db.set_state(user_id, ASK_TIMEZONE)
        return ASK_ZONE
    return _save_schedule(db, user_id, offset, now)


def _receive_timezone(db, user_id, text, now) -> str:
    if text in MOSCOW_WORDS:
        return _save_schedule(db, user_id, MOSCOW_OFFSET, now)
    value = parse_time(text)
    if value is None:
        return "Не понял время.\n" + ASK_ZONE
    return _save_schedule(db, user_id, offset_from_local_time(value, now), now)


def _save_schedule(db, user_id, offset, now) -> str:
    user = db.get_user(user_id)
    days, send_time = user["draft_days"], user["draft_time"]
    send_at = first_send_at(send_time, offset, now)
    db.update_user(
        user_id,
        interval_days=days,
        send_time=send_time,
        utc_offset=offset,
        next_send_at=send_at.isoformat(),
    )
    db.set_state(user_id, READY)
    local = send_at + timedelta(minutes=offset)
    note = "\nРассылка на паузе: нажмите «Возобновить»." if user["paused"] else ""
    return (
        f"Готово: {describe_interval(days)} в {send_time}.\n"
        f"Первая выдача — {local:%d.%m в %H:%M}.{note}"
    )


def _command(db, user_id, state, question, action, rest, file) -> str:
    db.set_state(user_id, state)
    if rest.strip() or file:
        return action(db, user_id, rest, file)
    if state == DELETING:
        return f"{_format_list(db.get_dishes(user_id))}\n\n{question}"
    return question


def _read_items(text, file) -> list[str]:
    return parse_file(*file) if file else parse_text(text)


def _format_list(dishes: list[str], limit: int | None = None) -> str:
    lines = [f"{i}. {name}" for i, name in enumerate(dishes[:limit], 1)]
    if limit and len(dishes) > limit:
        lines.append(f"…и ещё {len(dishes) - limit}")
    return "\n".join([f"Блюд в списке: {len(dishes)}", *lines])


def _receive_list(db, user_id, text, file) -> str:
    try:
        dishes = _read_items(text, file)
    except ListError as error:
        return f"{error}\n{ASK_LIST}"

    if len(dishes) < MIN_DISHES:
        return f"Нужно хотя бы {MIN_DISHES} разных блюда.\n{ASK_LIST}"

    db.replace_dishes(user_id, dishes)
    return _go_home(db, user_id, f"Сохранил.\n{_format_list(dishes, PREVIEW_SIZE)}")


def _add(db, user_id, text, file) -> str:
    try:
        items = _read_items(text, file)
    except ListError as error:
        return f"{error}\n{ASK_ADD}"
    if not items:
        return ASK_ADD

    existing = db.get_dishes(user_id)
    keys = {dish_key(name) for name in existing}
    new = [name for name in items if dish_key(name) not in keys]
    if len(existing) + len(new) > MAX_DISHES:
        return f"В списке может быть не больше {MAX_DISHES} блюд.\n{ASK_ADD}"

    db.add_dishes(user_id, new)

    answer = []
    if new:
        answer.append("Добавил: " + ", ".join(new[:PREVIEW_SIZE]))
        if len(new) > PREVIEW_SIZE:
            answer[-1] += f" и ещё {len(new) - PREVIEW_SIZE}"
    if len(items) > len(new):
        answer.append(f"Уже были в списке: {len(items) - len(new)}")
    answer.append(f"Всего блюд: {len(existing) + len(new)}")
    return _go_home(db, user_id, "\n".join(answer))


def _delete(db, user_id, text, file) -> str:
    try:
        items = _read_items(text, file)
    except ListError as error:
        return f"{error}\n{ASK_DELETE}"
    if not items:
        return ASK_DELETE

    dishes = db.get_dishes(user_id)
    by_key = {dish_key(name): name for name in dishes}
    found, missing = [], []
    for item in items:
        name = by_key.get(dish_key(item))
        # номера считаем по списку до удаления
        if name is None and item.isdecimal() and 1 <= int(item) <= len(dishes):
            name = dishes[int(item) - 1]
        if name is None:
            missing.append(item)
        elif name not in found:
            found.append(name)

    db.delete_dishes(user_id, found)
    left = len(dishes) - len(found)

    answer = []
    if found:
        answer.append("Удалил: " + ", ".join(found[:PREVIEW_SIZE]))
        if len(found) > PREVIEW_SIZE:
            answer[-1] += f" и ещё {len(found) - PREVIEW_SIZE}"
    for item in missing[:PREVIEW_SIZE]:
        similar = get_close_matches(dish_key(item), by_key, n=1, cutoff=0.7)
        hint = ""
        if similar and by_key[similar[0]] not in found:
            hint = f" Возможно, «{by_key[similar[0]]}»? Напишите «удалить {by_key[similar[0]]}»."
        answer.append(f"Не нашёл «{item}».{hint}")

    if not left:
        db.set_state(user_id, WAITING_LIST)
        answer.append("Список пуст. " + ASK_LIST)
    else:
        answer.append(f"Всего блюд: {left}")
        if found:
            return _go_home(db, user_id, "\n".join(answer))
        # ничего не нашли — остаёмся в режиме удаления и ждём новую попытку
        db.set_state(user_id, DELETING)
    return "\n".join(answer)
