import random
import sqlite3

WAITING_LIST = "waiting_list"
WAITING_INTERVAL = "waiting_interval"
ADDING = "adding"
DELETING = "deleting"
ASK_TIME = "ask_time"
ASK_TIMEZONE = "ask_timezone"
READY = "ready"
COOKING = "cooking"
CONFIRM_COOKING = "confirm_cooking"

# колонки, добавленные после первой версии: их нужно досоздать в старой базе
NEW_USER_COLUMNS = {
    "interval_days": "INTEGER",
    "send_time": "TEXT",       # "17:00" по времени пользователя
    "utc_offset": "INTEGER",   # минуты
    "next_send_at": "TEXT",    # ISO, UTC
    "draft_days": "INTEGER",   # ответы, пока настройка не закончена
    "draft_time": "TEXT",
    "current_dish_id": "INTEGER",  # последнее выданное блюдо
    "round_active": "INTEGER",     # 1 — очередь уже перемешана
    "draft_dish": "TEXT",          # блюдо, о котором переспросили
    "paused": "INTEGER",           # 1 — рассылка на паузе
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    state   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dishes (
    id       INTEGER PRIMARY KEY,
    user_id  INTEGER NOT NULL REFERENCES users(user_id),
    name     TEXT NOT NULL,
    position INTEGER NOT NULL,
    is_done  INTEGER NOT NULL DEFAULT 0
);
"""


class Database:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        existing = {row[1] for row in self.conn.execute("PRAGMA table_info(users)")}
        with self.conn:
            for name, kind in NEW_USER_COLUMNS.items():
                if name not in existing:
                    self.conn.execute(f"ALTER TABLE users ADD COLUMN {name} {kind}")
            if "round_active" not in existing:
                # у кого блюдо уже выдавалось, круг продолжается
                self.conn.execute(
                    "UPDATE users SET round_active = 1 WHERE current_dish_id IS NOT NULL"
                )

    def get_user(self, user_id: int) -> dict:
        columns = list(NEW_USER_COLUMNS)
        row = self.conn.execute(
            f"SELECT {', '.join(columns)} FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return dict(zip(columns, row or [None] * len(columns)))

    def update_user(self, user_id: int, **values) -> None:
        unknown = set(values) - set(NEW_USER_COLUMNS)
        if unknown:
            raise ValueError(f"Неизвестные поля: {unknown}")
        assignments = ", ".join(f"{name} = ?" for name in values)
        with self.conn:
            self.conn.execute(
                f"UPDATE users SET {assignments} WHERE user_id = ?",
                (*values.values(), user_id),
            )

    def has_schedule(self, user_id: int) -> bool:
        return self.get_user(user_id)["next_send_at"] is not None

    def get_state(self, user_id: int) -> str | None:
        row = self.conn.execute(
            "SELECT state FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row[0] if row else None

    def set_state(self, user_id: int, state: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO users (user_id, state) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET state = excluded.state",
                (user_id, state),
            )

    def replace_dishes(self, user_id: int, names: list[str]) -> None:
        """Заменяет весь список пользователя. Пользователь уже должен быть в базе."""
        with self.conn:
            self.conn.execute("DELETE FROM dishes WHERE user_id = ?", (user_id,))
            self.conn.execute(
                "UPDATE users SET current_dish_id = NULL, round_active = NULL "
                "WHERE user_id = ?",
                (user_id,),
            )
            self.conn.executemany(
                "INSERT INTO dishes (user_id, name, position) VALUES (?, ?, ?)",
                [(user_id, name, i) for i, name in enumerate(names)],
            )

    def get_dishes(self, user_id: int) -> list[str]:
        rows = self.conn.execute(
            "SELECT name FROM dishes WHERE user_id = ? ORDER BY id", (user_id,)
        )
        return [row[0] for row in rows]

    def get_queue(self, user_id: int) -> list[str]:
        """Блюда в порядке выдачи (get_dishes — в порядке добавления)."""
        rows = self.conn.execute(
            "SELECT name FROM dishes WHERE user_id = ? ORDER BY position", (user_id,)
        )
        return [row[0] for row in rows]

    def add_dishes(self, user_id: int, names: list[str]) -> None:
        """Добавляет блюда на случайные места в текущей очереди."""
        with self.conn:
            rows = self.conn.execute(
                "SELECT id FROM dishes WHERE user_id = ? ORDER BY position", (user_id,)
            )
            queue = [row[0] for row in rows]
            for name in names:
                new_id = self.conn.execute(
                    "INSERT INTO dishes (user_id, name, position) VALUES (?, ?, 0)",
                    (user_id, name),
                ).lastrowid
                queue.insert(random.randint(0, len(queue)), new_id)
            self.conn.executemany(
                "UPDATE dishes SET position = ? WHERE id = ?",
                [(position, dish_id) for position, dish_id in enumerate(queue)],
            )

    def delete_dishes(self, user_id: int, names: list[str]) -> None:
        with self.conn:
            self.conn.executemany(
                "UPDATE users SET current_dish_id = NULL WHERE user_id = ? AND "
                "current_dish_id IN (SELECT id FROM dishes WHERE user_id = ? AND name = ?)",
                [(user_id, user_id, name) for name in names],
            )
            self.conn.executemany(
                "DELETE FROM dishes WHERE user_id = ? AND name = ?",
                [(user_id, name) for name in names],
            )

    # --- очередь выдачи ---

    def get_current_dish(self, user_id: int) -> str | None:
        row = self.conn.execute(
            "SELECT dishes.name FROM users JOIN dishes ON dishes.id = users.current_dish_id "
            "WHERE users.user_id = ?",
            (user_id,),
        ).fetchone()
        return row[0] if row else None

    def pick_next(self, user_id: int) -> tuple[int, str] | None:
        """Выбирает следующее блюдо, но ещё не считает его выданным."""
        user = self.get_user(user_id)
        current = user["current_dish_id"]
        rows = self._queue_rows(user_id)
        if not rows:
            return None
        left = [(i, name) for i, name, done in rows if not done and i != current]
        if left and user["round_active"]:
            return left[0]
        return self._start_round(user_id, current)

    def mark_cooking(self, user_id: int, names: list[str]) -> str | None:
        """Пользователь готовит names (пустой список — блюдо не из списка).

        Приготовленное уходит в конец очереди. Если предложенное блюдо не готовят,
        оно остаётся в круге на случайном месте, но не следующим.
        Возвращает название отложенного блюда.
        """
        if not self._queue_rows(user_id):
            return None
        if not self.get_user(user_id)["round_active"]:
            self._start_round(user_id, None)
        current = self.get_user(user_id)["current_dish_id"]
        rows = self._queue_rows(user_id)
        cooked = [i for i, name, _ in rows if name in names]
        # предложенное блюдо, если готовят именно его, остаётся на своём месте
        moved = [i for i in cooked if i != current]
        queue = [i for i, _, _ in rows if i not in moved]

        postponed = None
        if current is not None and current not in cooked:
            postponed = next((name for i, name, _ in rows if i == current), None)
            queue.remove(current)
            waiting = [i for i, _, done in rows if not done and i in queue]
            place = queue.index(random.choice(waiting)) + 1 if waiting else 0
            queue.insert(place, current)
            # предложение снято: блюдо не получит отметку при следующей выдаче
            self.update_user(user_id, current_dish_id=None)

        order = queue + moved
        with self.conn:
            self._save_order(order)
        return postponed

    def _queue_rows(self, user_id: int) -> list[tuple[int, str, int]]:
        return self.conn.execute(
            "SELECT id, name, is_done FROM dishes WHERE user_id = ? ORDER BY position",
            (user_id,),
        ).fetchall()

    def _save_order(self, dish_ids: list[int]) -> None:
        self.conn.executemany(
            "UPDATE dishes SET position = ? WHERE id = ?",
            [(position, dish_id) for position, dish_id in enumerate(dish_ids)],
        )

    def _start_round(self, user_id: int, previous: int | None) -> tuple[int, str]:
        """Новый круг: снимаем отметки и перемешиваем."""
        queue = [(i, name) for i, name, _ in self._queue_rows(user_id)]
        random.shuffle(queue)
        if len(queue) > 1 and queue[0][0] == previous:
            queue.append(queue.pop(0))  # не повторяем блюдо два раза подряд
        with self.conn:
            self.conn.execute("UPDATE dishes SET is_done = 0 WHERE user_id = ?", (user_id,))
            self.conn.execute(
                "UPDATE users SET current_dish_id = NULL, round_active = 1 WHERE user_id = ?",
                (user_id,),
            )
            self._save_order([i for i, _ in queue])
        return queue[0]

    def commit_issue(self, user_id: int, dish_id: int) -> None:
        """Блюдо отправлено: прошлое отмечаем как использованное, это — текущее."""
        current = self.get_user(user_id)["current_dish_id"]
        with self.conn:
            self.conn.execute("UPDATE dishes SET is_done = 1 WHERE id = ?", (current,))
            self.conn.execute(
                "UPDATE users SET current_dish_id = ? WHERE user_id = ?", (dish_id, user_id)
            )

    # --- расписание ---

    def get_schedules(self) -> list[tuple[int, str, int]]:
        return self.conn.execute(
            "SELECT user_id, next_send_at, interval_days FROM users "
            "WHERE next_send_at IS NOT NULL AND COALESCE(paused, 0) = 0"
        ).fetchall()

    def move_schedule(self, user_id: int, planned: str, following: str) -> None:
        """Не трогает расписание, если пользователь успел его изменить."""
        with self.conn:
            self.conn.execute(
                "UPDATE users SET next_send_at = ? WHERE user_id = ? AND next_send_at = ?",
                (following, user_id, planned),
            )
