import hashlib
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta

from .config import (
    ANALYSIS_PROMPT_VERSION,
    AUTO_REPLY_BODY_MARKERS,
    AUTO_REPLY_SENDER_MARKERS,
    DB_PATH,
    DUPLICATE_SIMILARITY_ANY_ACTION,
    DUPLICATE_SIMILARITY_SAME_ACTION,
    SHORT_REPLY_CHARS,
    INITIAL_LOOKBACK_DAYS,
    OPEN_TASK_STATUSES,
    TASK_ORIGINS,
    TRACK_REQUESTED_TASKS,
)

def utc_now():
    return datetime.now(timezone.utc)


def to_timestamp(value):
    if not value:
        return 0

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.timestamp()


def format_date(timestamp):
    if not timestamp:
        return "Дата неизвестна"

    return datetime.fromtimestamp(
        timestamp,
        timezone.utc,
    ).astimezone().strftime("%d.%m.%Y %H:%M")


def format_duration(seconds):
    if seconds < 1:
        return f"{seconds * 1000:.0f} мс"

    if seconds < 60:
        return f"{seconds:.2f} сек."

    minutes = int(seconds // 60)
    remaining = seconds % 60

    return f"{minutes} мин. {remaining:.1f} сек."


def print_duration(label, seconds):
    print(
        f"  Время: {label}: {format_duration(seconds)}",
        flush=True,
    )


def parse_datetime(value):
    if not value:
        return None

    try:
        result = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)

        return result.timestamp()

    except (ValueError, TypeError):
        return None


@contextmanager
def get_db_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        with connection:
            yield connection
    finally:
        connection.close()


def add_column_if_missing(connection, table, column, definition):
    columns = {
        row["name"]
        for row in connection.execute(
            f"PRAGMA table_info({table})"
        ).fetchall()
    }

    if column not in columns:
        connection.execute(
            f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
        )


def initialize_database():
    started = time.perf_counter()

    with get_db_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS emails (
                direction TEXT NOT NULL,
                item_id TEXT NOT NULL,
                folder_id TEXT NOT NULL,
                folder_name TEXT,
                conversation_id TEXT,
                subject TEXT,
                sender TEXT,
                recipients TEXT,
                message_date REAL,
                body TEXT,
                saved_at REAL NOT NULL,
                PRIMARY KEY (direction, item_id, folder_id)
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_emails_conversation
            ON emails(conversation_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_emails_date
            ON emails(message_date)
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS sync_state (
                direction TEXT NOT NULL,
                folder_id TEXT NOT NULL,
                folder_name TEXT,
                last_successful_sync REAL NOT NULL,
                PRIMARY KEY (direction, folder_id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_key TEXT NOT NULL UNIQUE,
                conversation_id TEXT,
                subject TEXT,
                summary TEXT,
                action_type TEXT,
                priority TEXT,
                deadline REAL,
                status TEXT NOT NULL DEFAULT 'new',
                responsible TEXT,
                source_message_date REAL,
                analysis_status TEXT NOT NULL DEFAULT 'pending',
                analysis_error TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversation_analysis (
                conversation_key TEXT PRIMARY KEY,
                conversation_id TEXT,
                subject TEXT,
                latest_message_id TEXT,
                latest_message_date REAL,
                analysis_status TEXT NOT NULL DEFAULT 'pending',
                analysis_error TEXT,
                analyzed_at REAL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)

        add_column_if_missing(
            connection,
            "conversation_analysis",
            "analyzed_prompt_version",
            "INTEGER NOT NULL DEFAULT 0",
        )

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_analysis_status
            ON conversation_analysis(analysis_status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_analysis_date
            ON conversation_analysis(latest_message_date)
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversation_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_key TEXT NOT NULL,
                task_fingerprint TEXT NOT NULL,
                conversation_id TEXT,
                subject TEXT,
                task_title TEXT,
                summary TEXT,
                action_type TEXT,
                priority TEXT,
                deadline REAL,
                status TEXT NOT NULL DEFAULT 'new',
                responsible TEXT,
                source_message_date REAL,
                analysis_status TEXT NOT NULL DEFAULT 'completed',
                analysis_error TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                UNIQUE(conversation_key, task_fingerprint)
            )
        """)

        add_column_if_missing(
            connection,
            "conversation_tasks",
            "task_kind",
            "TEXT NOT NULL DEFAULT 'explicit'",
        )

        add_column_if_missing(
            connection,
            "conversation_tasks",
            "task_origin",
            "TEXT NOT NULL DEFAULT 'assigned'",
        )

        # Подтверждение последней смены статуса (дата письма и цитата).
        add_column_if_missing(
            connection,
            "conversation_tasks",
            "status_evidence_date",
            "REAL",
        )

        add_column_if_missing(
            connection,
            "conversation_tasks",
            "status_evidence_quote",
            "TEXT",
        )

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_ct_status
            ON conversation_tasks(status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_ct_priority
            ON conversation_tasks(priority)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_ct_deadline
            ON conversation_tasks(deadline)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_ct_conversation
            ON conversation_tasks(conversation_key)
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS analysis_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_key TEXT NOT NULL,
                prompt_version INTEGER NOT NULL,
                model TEXT NOT NULL,
                response_json TEXT,
                tasks_found INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_analysis_results_key
            ON analysis_results(conversation_key)
        """)

    print_duration(
        "инициализация SQLite",
        time.perf_counter() - started,
    )


def normalize_subject(subject):
    subject = (subject or "").strip()
    previous = None

    while subject != previous:
        previous = subject

        subject = re.sub(
            r"^(RE|FW|FWD|ОТВ|ПЕР)\s*:\s*",
            "",
            subject,
            flags=re.IGNORECASE,
        ).strip()

    return subject.casefold()


def get_conversation_key(conversation_id, subject):
    if conversation_id:
        return "conversation:" + str(conversation_id)

    normalized = normalize_subject(subject)

    if not normalized:
        return None

    return "subject:" + normalized


def enqueue_conversation_analysis(
    conversation_key,
    conversation_id,
    subject,
    message_id,
    message_date,
):
    if not conversation_key:
        return

    now = utc_now().timestamp()

    with get_db_connection() as connection:
        existing = connection.execute("""
            SELECT latest_message_id, latest_message_date
            FROM conversation_analysis
            WHERE conversation_key = ?
        """, (conversation_key,)).fetchone()

        if existing:
            old_date = existing["latest_message_date"] or 0
            new_date = message_date or 0

            if (
                existing["latest_message_id"] == message_id
                and old_date == new_date
            ):
                return

            # Более старое письмо тоже может изменить контекст.
            # Но оно не заменяет сведения о последнем письме.
            if new_date < old_date:
                message_id = existing["latest_message_id"]
                message_date = existing["latest_message_date"]

        connection.execute("""
            INSERT INTO conversation_analysis (
                conversation_key,
                conversation_id,
                subject,
                latest_message_id,
                latest_message_date,
                analysis_status,
                analysis_error,
                analyzed_at,
                analyzed_prompt_version,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'pending', NULL, NULL, 0, ?, ?)

            ON CONFLICT(conversation_key)
            DO UPDATE SET
                conversation_id = excluded.conversation_id,
                subject = excluded.subject,
                latest_message_id = excluded.latest_message_id,
                latest_message_date = excluded.latest_message_date,
                analysis_status = 'pending',
                analysis_error = NULL,
                analyzed_at = NULL,
                updated_at = excluded.updated_at
        """, (
            conversation_key,
            conversation_id,
            subject or "",
            message_id,
            message_date,
            now,
            now,
        ))


def get_analysis_statistics():
    with get_db_connection() as connection:
        rows = connection.execute("""
            SELECT analysis_status, COUNT(*) AS count
            FROM conversation_analysis
            GROUP BY analysis_status
        """).fetchall()

        total = connection.execute("""
            SELECT COUNT(*) FROM conversation_analysis
        """).fetchone()[0]

    return total, {
        row["analysis_status"]: row["count"]
        for row in rows
    }


def print_analysis_statistics():
    total, states = get_analysis_statistics()

    print("\nОчередь анализа переписок:")
    print(f"Всего переписок в очереди: {total}")

    for state in ("pending", "completed", "error", "skipped"):
        print(f"  {state}: {states.get(state, 0)}")


def get_pending_conversations(limit=None):
    sql = """
        SELECT *
        FROM conversation_analysis
        WHERE analysis_status = 'pending'
        ORDER BY
            -- Сначала переписки с открытыми задачами: именно у них
            -- нужно проверять статус.
            CASE WHEN EXISTS (
                SELECT 1 FROM conversation_tasks AS ct
                WHERE ct.conversation_key = conversation_analysis.conversation_key
                  AND ct.status IN ('new', 'needs_review', 'waiting')
            ) THEN 0 ELSE 1 END,
            latest_message_date DESC
    """

    params = ()

    if limit is not None:
        sql += " LIMIT ?"
        params = (limit,)

    with get_db_connection() as connection:
        return connection.execute(sql, params).fetchall()


def seed_analysis_queue_from_existing_emails():
    started = time.perf_counter()

    with get_db_connection() as connection:
        emails = connection.execute("""
            SELECT conversation_id, subject, item_id, message_date
            FROM emails
            ORDER BY message_date ASC
        """).fetchall()

    latest_by_conversation = {}

    for email in emails:
        conversation_key = get_conversation_key(
            email["conversation_id"],
            email["subject"],
        )

        if not conversation_key:
            continue

        current = latest_by_conversation.get(conversation_key)
        message_date = email["message_date"] or 0

        if current is None or message_date >= current["message_date"]:
            latest_by_conversation[conversation_key] = {
                "conversation_id": email["conversation_id"],
                "subject": email["subject"] or "",
                "message_id": email["item_id"],
                "message_date": message_date,
            }

    for conversation_key, latest in latest_by_conversation.items():
        enqueue_conversation_analysis(
            conversation_key=conversation_key,
            conversation_id=latest["conversation_id"],
            subject=latest["subject"],
            message_id=latest["message_id"],
            message_date=latest["message_date"],
        )

    print("\nПервичное заполнение очереди анализа:")
    print(f"Писем просмотрено: {len(emails)}")
    print(f"Переписок найдено: {len(latest_by_conversation)}")

    print_duration(
        "заполнение очереди",
        time.perf_counter() - started,
    )


def requeue_old_analysis_versions():
    now = utc_now().timestamp()

    with get_db_connection() as connection:
        cursor = connection.execute("""
            UPDATE conversation_analysis
            SET
                analysis_status = 'pending',
                analysis_error = NULL,
                analyzed_at = NULL,
                updated_at = ?
            WHERE analyzed_prompt_version < ?
              AND analysis_status IN ('completed', 'skipped')
        """, (
            now,
            ANALYSIS_PROMPT_VERSION,
        ))

        updated = cursor.rowcount

    print("\nПроверка версии анализа:")
    print(f"Текущая версия анализа: {ANALYSIS_PROMPT_VERSION}")
    print(f"Переписок поставлено на повторный анализ: {updated}")


def get_sync_watermark(direction, folder_id):
    now = utc_now()

    with get_db_connection() as connection:
        state = connection.execute("""
            SELECT last_successful_sync
            FROM sync_state
            WHERE direction = ? AND folder_id = ?
        """, (direction, folder_id)).fetchone()

        if state:
            return datetime.fromtimestamp(
                state["last_successful_sync"],
                timezone.utc,
            )

        existing = connection.execute("""
            SELECT MAX(message_date) AS max_date
            FROM emails
            WHERE direction = ? AND folder_id = ?
        """, (direction, folder_id)).fetchone()

    if existing and existing["max_date"]:
        return datetime.fromtimestamp(
            existing["max_date"],
            timezone.utc,
        )

    return now - timedelta(days=INITIAL_LOOKBACK_DAYS)


def update_sync_watermark(
    direction,
    folder_id,
    folder_name,
    timestamp,
):
    with get_db_connection() as connection:
        connection.execute("""
            INSERT INTO sync_state (
                direction,
                folder_id,
                folder_name,
                last_successful_sync
            )
            VALUES (?, ?, ?, ?)

            ON CONFLICT(direction, folder_id)
            DO UPDATE SET
                folder_name = excluded.folder_name,
                last_successful_sync = excluded.last_successful_sync
        """, (
            direction,
            folder_id,
            folder_name,
            timestamp,
        ))


def save_email(
    direction,
    message,
    folder,
    folder_name,
    message_date,
):
    started = time.perf_counter()

    item_id = str(message.id or "")
    folder_id = str(folder.id or "")

    if not item_id or not folder_id:
        raise ValueError("У письма отсутствует ID или ID папки")

    conversation = getattr(message, "conversation_id", None)
    conversation_id = None

    if conversation:
        conversation_id = getattr(conversation, "id", None)

        if conversation_id is None:
            conversation_id = str(conversation)

    subject = message.subject or ""

    sender = ""

    if message.sender:
        sender = message.sender.email_address or ""

    recipients = []

    for recipient in (message.to_recipients or []):
        if recipient.email_address:
            recipients.append(recipient.email_address)

    recipients_text = "; ".join(recipients)
    body = str(message.body or "")
    timestamp = to_timestamp(message_date)

    with get_db_connection() as connection:
        previous = connection.execute("""
            SELECT conversation_id, subject, sender, recipients,
                   message_date, body
            FROM emails
            WHERE direction = ?
              AND item_id = ?
              AND folder_id = ?
        """, (
            direction,
            item_id,
            folder_id,
        )).fetchone()

        changed = (
            previous is None
            or previous["conversation_id"] != conversation_id
            or previous["subject"] != subject
            or previous["sender"] != sender
            or previous["recipients"] != recipients_text
            or previous["message_date"] != timestamp
            or previous["body"] != body
        )

        connection.execute("""
            INSERT INTO emails (
                direction,
                item_id,
                folder_id,
                folder_name,
                conversation_id,
                subject,
                sender,
                recipients,
                message_date,
                body,
                saved_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

            ON CONFLICT(direction, item_id, folder_id)
            DO UPDATE SET
                folder_name = excluded.folder_name,
                conversation_id = excluded.conversation_id,
                subject = excluded.subject,
                sender = excluded.sender,
                recipients = excluded.recipients,
                message_date = excluded.message_date,
                body = excluded.body,
                saved_at = excluded.saved_at
        """, (
            direction,
            item_id,
            folder_id,
            folder_name,
            conversation_id,
            subject,
            sender,
            recipients_text,
            timestamp,
            body,
            utc_now().timestamp(),
        ))

    if changed:
        conversation_key = get_conversation_key(
            conversation_id,
            subject,
        )

        enqueue_conversation_analysis(
            conversation_key=conversation_key,
            conversation_id=conversation_id,
            subject=subject,
            message_id=item_id,
            message_date=timestamp,
        )

    return time.perf_counter() - started


def get_emails_for_conversation(conversation_key):
    with get_db_connection() as connection:
        if conversation_key.startswith("conversation:"):
            conversation_id = conversation_key[len("conversation:"):]

            rows = connection.execute("""
                SELECT *
                FROM emails
                WHERE conversation_id = ?
                ORDER BY message_date ASC
            """, (conversation_id,)).fetchall()

        else:
            normalized = conversation_key[len("subject:"):]

            rows = connection.execute("""
                SELECT *
                FROM emails
                WHERE LOWER(TRIM(subject)) != ''
                ORDER BY message_date ASC
            """).fetchall()

            rows = [
                row for row in rows
                if normalize_subject(row["subject"]) == normalized
            ]

    unique = {}

    for row in rows:
        identity = (row["direction"], row["item_id"])

        if identity not in unique:
            unique[identity] = row
        else:
            old = unique[identity]

            if (row["message_date"] or 0) > (old["message_date"] or 0):
                unique[identity] = row

    result = list(unique.values())

    result.sort(
        key=lambda item: item["message_date"] or 0
    )

    return result


def get_open_tasks_for_conversation(conversation_key):
    """Return active task identities for lifecycle checks by the model."""
    with get_db_connection() as connection:
        return connection.execute("""
            SELECT id, task_title, summary, action_type, deadline, status,
                   task_origin, source_message_date, status_evidence_date
            FROM conversation_tasks
            WHERE conversation_key = ?
              AND status IN ('new', 'needs_review', 'waiting')
            ORDER BY id
        """, (conversation_key,)).fetchall()


def set_task_status(task_id, status):
    """Manually change a task lifecycle state from the desktop viewer."""
    if status not in {"new", "needs_review", "waiting", "completed", "cancelled"}:
        raise ValueError(f"Недопустимый статус задачи: {status}")

    now = utc_now().timestamp()
    # Для ручного «ожидания ответа» точкой отсчёта служит текущий момент:
    # любое входящее письмо позже вернёт задачу в активные.
    evidence_date = now if status == "waiting" else None
    with get_db_connection() as connection:
        cursor = connection.execute("""
            UPDATE conversation_tasks
            SET status = ?,
                status_evidence_date = ?,
                status_evidence_quote = NULL,
                updated_at = ?
            WHERE id = ?
        """, (status, evidence_date, now, task_id))
        if cursor.rowcount == 0:
            return False
    return True


def save_analysis_result(
    conversation_key,
    raw_response,
    tasks_found,
    model_name,
):
    now = utc_now().timestamp()

    with get_db_connection() as connection:
        connection.execute("""
            INSERT INTO analysis_results (
                conversation_key,
                prompt_version,
                model,
                response_json,
                tasks_found,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            conversation_key,
            ANALYSIS_PROMPT_VERSION,
            model_name,
            raw_response,
            tasks_found,
            now,
        ))


def is_user_responsible(responsible):
    """
    Разрешаем сохранять только задачи, где модель явно указала
    Дмитрия Раевского.

    Пустое значение, другое имя или неопределённый ответ
    не проходят проверку.
    """

    if not responsible:
        return False

    value = responsible.strip().casefold()
    value = re.sub(r"\s+", " ", value)

    allowed_values = {
        "дмитрий раевский",
        "дмитрий раевский.",
        "d.raevskiy@best-holding.com",
        "d.raevskiy",
    }

    return value in allowed_values


def make_task_fingerprint(task):
    identity = "|".join([
        (task.get("task_title") or "").strip().casefold(),
        (task.get("action_type") or "").strip().casefold(),
        (task.get("responsible") or "").strip().casefold(),
    ])

    return hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()


def set_tasks_status(task_ids, status):
    """Меняет статус сразу нескольких задач одной транзакцией.

    Возвращает количество изменённых задач.
    """
    if status not in {"new", "needs_review", "waiting", "completed", "cancelled"}:
        raise ValueError(f"Недопустимый статус задачи: {status}")

    task_ids = [int(task_id) for task_id in task_ids]
    if not task_ids:
        return 0

    now = utc_now().timestamp()
    evidence_date = now if status == "waiting" else None
    changed = 0

    with get_db_connection() as connection:
        for task_id in task_ids:
            cursor = connection.execute("""
                UPDATE conversation_tasks
                SET status = ?,
                    status_evidence_date = ?,
                    status_evidence_quote = NULL,
                    updated_at = ?
                WHERE id = ?
            """, (status, evidence_date, now, task_id))
            changed += cursor.rowcount

    return changed


def get_known_tasks_for_conversation(conversation_key):
    """Все сохранённые задачи переписки (открытые и закрытые).

    Используется, чтобы модель не создавала повторно уже известные задачи.
    """
    with get_db_connection() as connection:
        return connection.execute("""
            SELECT id, task_title, action_type, status, task_fingerprint
            FROM conversation_tasks
            WHERE conversation_key = ?
            ORDER BY id
        """, (conversation_key,)).fetchall()


def _title_words(title):
    words = re.findall(r"[a-zа-яё0-9]+", (title or "").casefold())
    return {
        word if any(char.isdigit() for char in word) else word[:5]
        for word in words
        if len(word) > 2
    }


def titles_similarity(first, second):
    """Похожесть формулировок (Жаккар по основам слов), от 0 до 1."""
    words_a = _title_words(first)
    words_b = _title_words(second)
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / len(words_a | words_b)


def _normalized_title(title):
    return " ".join(re.findall(r"[a-zа-яё0-9]+", (title or "").casefold()))


def is_duplicate_task(first_title, first_action, second_title, second_action,
                      same_action_threshold=None, any_action_threshold=None):
    """Одна и та же задача, сформулированная по-разному?

    - одинаковая формулировка - дубль при любом типе действия (модель нередко
      возвращает одну задачу с разными action_type);
    - очень похожая формулировка (>= any) - дубль при любом типе действия;
    - умеренно похожая (>= same) - дубль только при одинаковом типе действия.
    """
    same_threshold = (
        DUPLICATE_SIMILARITY_SAME_ACTION
        if same_action_threshold is None else same_action_threshold
    )
    any_threshold = (
        DUPLICATE_SIMILARITY_ANY_ACTION
        if any_action_threshold is None else any_action_threshold
    )

    if _normalized_title(first_title) == _normalized_title(second_title):
        return True

    similarity = titles_similarity(first_title, second_title)

    if similarity >= any_threshold:
        return True

    return first_action == second_action and similarity >= same_threshold


def _new_text(body):
    """Текст письма без HTML, цитат предыдущих писем и подписи."""
    text = re.sub(r"<[^>]+>", " ", body or "")
    text = re.split(
        r"(?im)\bс уважением\b|^\s*--|\bfrom:|\bsent:|\bот:|"
        r"\bотправлено:|\bwrote:|\bпишет:|^>",
        text,
        maxsplit=1,
    )[0]
    return re.sub(r"\s+", " ", text).strip()


_ACK_ONLY = re.compile(
    r"^(?:(?:ок|окей|ok|okay|хорошо|ладно|спасибо|благодарю|благодарим|"
    r"принято|принял[аи]?|поняла|понял[аи]?|понятно|ясно|получил[аи]?|"
    r"увидел[аи]?|добрый день|здравствуйте)[\s.,!;:)\-]*)+$",
    re.IGNORECASE,
)


def is_substantive(email):
    """Письмо по существу: не автоответ и не короткое подтверждение.

    Свои письма Дмитрия всегда считаются содержательными.
    """
    if is_auto_reply(email):
        return False
    if email["direction"] == "sent":
        return True
    text = _new_text(email["body"])
    # Пустым подтверждением считается только короткое письмо, состоящее из
    # слов вроде «ок», «хорошо», «спасибо», «принято». Короткие ответы по
    # существу («Готово», «Проверили, всё ок», «Да») остаются содержательными.
    return not (len(text) <= SHORT_REPLY_CHARS and _ACK_ONLY.match(text))


def is_auto_reply(email):
    """Автоответ или служебное письмо (например, регистрация заявки)."""
    sender = (email["sender"] or "").casefold()
    if any(marker in sender for marker in AUTO_REPLY_SENDER_MARKERS):
        return True

    body = re.sub(r"<[^>]+>", " ", email["body"] or "")[:800]
    body = re.sub(r"\s+", " ", body).casefold()
    return any(marker in body for marker in AUTO_REPLY_BODY_MARKERS)


def save_conversation_tasks(conversation, emails, tasks):
    """Сохраняет НОВЫЕ задачи, найденные моделью.

    Статусы здесь не меняются: этим занимается apply_status_updates.
    Если задача совпадает с уже известной (по отпечатку или похожей
    формулировке при том же типе действия), новая запись не создаётся:
    у открытой задачи обновляются детали, закрытая не воскрешается.
    """
    if not emails:
        return 0

    now = utc_now().timestamp()

    conversation_key = conversation["conversation_key"]
    conversation_id = conversation["conversation_id"]
    subject = conversation["subject"]

    saved = 0

    # Задача-отслеживание (requested) сразу получает статус «ожидание ответа»,
    # если последнее письмо переписки (не считая автоответов) написал
    # Дмитрий: он свою часть сделал, ответа ещё нет.
    last_real = next(
        (email for email in reversed(emails) if not is_auto_reply(email)),
        emails[-1],
    )
    last_is_mine = last_real["direction"] == "sent"
    last_quote = re.sub(
        r"\s+", " ",
        re.sub(r"<[^>]+>", " ", last_real["body"] or ""),
    ).strip()[:200]

    with get_db_connection() as connection:
        known = [
            dict(row)
            for row in connection.execute("""
                SELECT id, task_title, action_type, status, task_fingerprint
                FROM conversation_tasks
                WHERE conversation_key = ?
            """, (conversation_key,)).fetchall()
        ]

        for task in tasks:
            title = (task.get("task_title") or "").strip()

            if not title:
                continue

            # --- фильтр ответственного ---
            responsible = (task.get("responsible") or "").strip()

            if not is_user_responsible(responsible):
                continue

            responsible = "Дмитрий Раевский"

            # --- тип действия ---
            action_type = task.get("action_type") or "другое"

            if action_type not in (
                "ответить",
                "согласовать",
                "проверить",
                "проконтролировать",
                "выполнить",
                "другое",
            ):
                action_type = "другое"

            # --- приоритет ---
            priority = task.get("priority") or "normal"

            if priority not in ("low", "normal", "high", "critical"):
                priority = "normal"

            # --- категория ---
            task_kind = task.get("task_kind") or "explicit"

            if task_kind not in ("explicit", "implied", "awaiting_response"):
                task_kind = "explicit"

            # --- происхождение ---
            task_origin = task.get("task_origin") or ""

            if task_origin not in TASK_ORIGINS:
                print(
                    f"Пропускаем задачу без корректного task_origin: {title}",
                    flush=True,
                )
                continue

            if task_origin == "requested" and not TRACK_REQUESTED_TASKS:
                continue

            # --- даты ---
            deadline = parse_datetime(task.get("deadline"))
            source_message_date = parse_datetime(
                task.get("source_message_date")
            )

            summary = (task.get("summary") or "").strip()

            fingerprint = make_task_fingerprint({
                "task_title": title,
                "action_type": action_type,
                "responsible": responsible,
            })

            # --- совпадение с уже известной задачей ---
            match = next(
                (
                    item for item in known
                    if item["task_fingerprint"] == fingerprint
                    or is_duplicate_task(
                        item["task_title"], item["action_type"],
                        title, action_type,
                    )
                ),
                None,
            )

            if match is not None:
                if match["status"] in OPEN_TASK_STATUSES:
                    connection.execute("""
                        UPDATE conversation_tasks
                        SET summary = ?,
                            priority = ?,
                            deadline = COALESCE(?, deadline),
                            source_message_date = COALESCE(
                                ?, source_message_date
                            ),
                            task_kind = ?,
                            analysis_status = 'completed',
                            analysis_error = NULL,
                            updated_at = ?
                        WHERE id = ?
                    """, (
                        summary,
                        priority,
                        deadline,
                        source_message_date,
                        task_kind,
                        now,
                        match["id"],
                    ))
                    saved += 1
                # Закрытая задача не воскрешается и не дублируется.
                continue

            initial_status = (
                "waiting"
                if task_origin == "requested" and last_is_mine
                else "new"
            )

            cursor = connection.execute("""
                INSERT INTO conversation_tasks (
                    conversation_key,
                    task_fingerprint,
                    conversation_id,
                    subject,
                    task_title,
                    summary,
                    action_type,
                    priority,
                    deadline,
                    status,
                    responsible,
                    source_message_date,
                    analysis_status,
                    analysis_error,
                    created_at,
                    updated_at,
                    task_kind,
                    task_origin
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, 'completed', NULL, ?, ?, ?, ?
                )
                ON CONFLICT(conversation_key, task_fingerprint) DO NOTHING
            """, (
                conversation_key,
                fingerprint,
                conversation_id,
                subject,
                title,
                summary,
                action_type,
                priority,
                deadline,
                initial_status,
                responsible,
                source_message_date,
                now,
                now,
                task_kind,
                task_origin,
            ))

            if cursor.rowcount and initial_status == "waiting":
                connection.execute("""
                    UPDATE conversation_tasks
                    SET status_evidence_date = ?,
                        status_evidence_quote = ?
                    WHERE id = ?
                """, (
                    last_real["message_date"] or now,
                    last_quote,
                    cursor.lastrowid,
                ))

            if cursor.rowcount:
                known.append({
                    "id": cursor.lastrowid,
                    "task_title": title,
                    "action_type": action_type,
                    "status": initial_status,
                    "task_fingerprint": fingerprint,
                })
                saved += 1

    return saved


def apply_status_updates(conversation_key, updates):
    """Применяет проверенные обновления статусов.

    updates - список словарей: task_id, status (значение для базы),
    evidence_date (timestamp или None), evidence_quote.
    Меняются только открытые задачи этой же переписки.
    """
    if not updates:
        return 0

    now = utc_now().timestamp()
    placeholders = ", ".join("?" for _ in OPEN_TASK_STATUSES)
    applied = 0

    with get_db_connection() as connection:
        for update in updates:
            cursor = connection.execute(f"""
                UPDATE conversation_tasks
                SET status = ?,
                    status_evidence_date = ?,
                    status_evidence_quote = ?,
                    updated_at = ?
                WHERE id = ?
                  AND conversation_key = ?
                  AND status IN ({placeholders})
            """, (
                update["status"],
                update.get("evidence_date"),
                update.get("evidence_quote"),
                now,
                update["task_id"],
                conversation_key,
                *OPEN_TASK_STATUSES,
            ))
            applied += cursor.rowcount

    return applied


def revert_stale_waiting(conversation_key, emails):
    """Возвращает waiting -> new, если после ожидания пришло входящее письмо.

    Правило детерминированное: если задача ждёт ответа, а после письма
    Дмитрия в переписке появилось новое входящее, ожидание закончилось и
    нужно либо действовать, либо закрыть задачу. Решение о закрытии
    принимает следующий шаг (определение статуса моделью).
    """
    incoming_dates = [
        email["message_date"]
        for email in emails
        if email["direction"] != "sent"
        and email["message_date"]
        and is_substantive(email)
    ]

    if not incoming_dates:
        return []

    latest_incoming = max(incoming_dates)
    now = utc_now().timestamp()
    reverted = []

    with get_db_connection() as connection:
        rows = connection.execute("""
            SELECT id, status_evidence_date
            FROM conversation_tasks
            WHERE conversation_key = ?
              AND status = 'waiting'
        """, (conversation_key,)).fetchall()

        for row in rows:
            evidence_date = row["status_evidence_date"]

            if evidence_date is not None and latest_incoming > evidence_date + 1:
                connection.execute("""
                    UPDATE conversation_tasks
                    SET status = 'new', updated_at = ?
                    WHERE id = ?
                """, (now, row["id"]))
                reverted.append(row["id"])

    return reverted


def mark_analysis_completed(conversation_key):
    now = utc_now().timestamp()

    with get_db_connection() as connection:
        connection.execute("""
            UPDATE conversation_analysis
            SET
                analysis_status = 'completed',
                analysis_error = NULL,
                analyzed_at = ?,
                analyzed_prompt_version = ?,
                updated_at = ?
            WHERE conversation_key = ?
        """, (
            now,
            ANALYSIS_PROMPT_VERSION,
            now,
            conversation_key,
        ))


def mark_analysis_error(conversation_key, error):
    now = utc_now().timestamp()

    with get_db_connection() as connection:
        connection.execute("""
            UPDATE conversation_analysis
            SET
                analysis_status = 'error',
                analysis_error = ?,
                updated_at = ?
            WHERE conversation_key = ?
        """, (
            str(error)[:2000],
            now,
            conversation_key,
        ))


def mark_analysis_skipped(conversation_key):
    now = utc_now().timestamp()

    with get_db_connection() as connection:
        connection.execute("""
            UPDATE conversation_analysis
            SET
                analysis_status = 'skipped',
                analysis_error = NULL,
                analyzed_at = ?,
                analyzed_prompt_version = ?,
                updated_at = ?
            WHERE conversation_key = ?
        """, (
            now,
            ANALYSIS_PROMPT_VERSION,
            now,
            conversation_key,
        ))
