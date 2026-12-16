import json
import sqlite3
import time
from pathlib import Path

from .config import DB_PATH, REPORT_LIMIT, TASK_ORIGIN_LABELS
from .database import get_db_connection, get_conversation_key, format_date, print_duration

def get_conversations():
    started = time.perf_counter()

    with get_db_connection() as connection:
        emails = connection.execute("""
            SELECT *
            FROM emails
            ORDER BY message_date DESC
        """).fetchall()

    conversations = {}

    for email in emails:
        key = get_conversation_key(
            email["conversation_id"],
            email["subject"],
        )

        if not key:
            continue

        reliable = email["conversation_id"] is not None

        if key not in conversations:
            conversations[key] = {
                "emails": [],
                "reliable": reliable,
            }

        conversations[key]["emails"].append(email)

    result = []

    for key, data in conversations.items():
        thread_emails = data["emails"]

        latest = max(
            thread_emails,
            key=lambda item: item["message_date"] or 0,
        )

        incoming_count = sum(
            1 for item in thread_emails
            if item["direction"] == "incoming"
        )

        sent_count = sum(
            1 for item in thread_emails
            if item["direction"] == "sent"
        )

        status = (
            "ВХОДЯЩЕЕ ПОСЛЕДНЕЕ"
            if latest["direction"] == "incoming"
            else "ТВОЙ ОТВЕТ ПОСЛЕДНИЙ"
        )

        result.append({
            "key": key,
            "subject": latest["subject"],
            "latest": latest,
            "status": status,
            "incoming_count": incoming_count,
            "sent_count": sent_count,
            "reliable": data["reliable"],
        })

    result.sort(
        key=lambda item: item["latest"]["message_date"] or 0,
        reverse=True,
    )

    print_duration(
        "группировка переписок",
        time.perf_counter() - started,
    )

    return result


def print_task_statistics():
    with get_db_connection() as connection:
        total = connection.execute("""
            SELECT COUNT(*) FROM conversation_tasks
        """).fetchone()[0]

        analysis_states = connection.execute("""
            SELECT analysis_status, COUNT(*)
            FROM conversation_tasks
            GROUP BY analysis_status
        """).fetchall()

        task_states = connection.execute("""
            SELECT status, COUNT(*)
            FROM conversation_tasks
            GROUP BY status
        """).fetchall()

        priorities = connection.execute("""
            SELECT priority, COUNT(*)
            FROM conversation_tasks
            GROUP BY priority
        """).fetchall()

        kinds = connection.execute("""
            SELECT task_kind, COUNT(*)
            FROM conversation_tasks
            GROUP BY task_kind
        """).fetchall()

        origins = connection.execute("""
            SELECT task_origin, COUNT(*)
            FROM conversation_tasks
            GROUP BY task_origin
        """).fetchall()

    print("\nЗадачи:")
    print(f"Всего задач: {total}")

    print("Категории задач:")
    if kinds:
        for kind, count in kinds:
            print(f"  {kind}: {count}")
    else:
        print("  Пока нет задач")

    print("Происхождение задач:")
    if origins:
        for origin, count in origins:
            label = TASK_ORIGIN_LABELS.get(origin, origin)
            print(f"  {label}: {count}")
    else:
        print("  Пока нет задач")

    print("Состояние анализа:")
    if analysis_states:
        for state, count in analysis_states:
            print(f"  {state}: {count}")
    else:
        print("  Пока нет задач")

    print("Статусы задач:")
    if task_states:
        for state, count in task_states:
            print(f"  {state}: {count}")
    else:
        print("  Пока нет задач")

    print("Приоритеты:")
    if priorities:
        for priority, count in priorities:
            print(f"  {priority}: {count}")
    else:
        print("  Пока нет задач")


def print_task_report(limit=30):
    with get_db_connection() as connection:
        tasks = connection.execute("""
            SELECT *
            FROM conversation_tasks
            WHERE status NOT IN ('completed', 'done', 'cancelled')
            ORDER BY
                CASE priority
                    WHEN 'critical' THEN 1
                    WHEN 'high' THEN 2
                    WHEN 'normal' THEN 3
                    ELSE 4
                END,
                CASE WHEN deadline IS NULL THEN 1 ELSE 0 END,
                deadline ASC,
                updated_at DESC
            LIMIT ?
        """, (limit,)).fetchall()

    print("\n" + "=" * 75)
    print("АКТУАЛЬНЫЕ ЗАДАЧИ")
    print("=" * 75)

    if not tasks:
        print("Активных задач пока нет.")
        return

    kind_labels = {
        "explicit": "Явное поручение",
        "implied": "Подразумеваемое действие",
        "awaiting_response": "Ожидается ответ",
    }

    for number, task in enumerate(tasks, start=1):
        print(
            f"\n{number}. [{task['priority']}] "
            f"{task['task_title']}"
        )

        print(f"   Переписка: {task['subject']}")
        print(
            f"   Категория: "
            f"{kind_labels.get(task['task_kind'], task['task_kind'])}"
        )

        origin = task["task_origin"]
        origin_label = TASK_ORIGIN_LABELS.get(origin, origin)
        print(f"   Происхождение: {origin_label}")

        print(f"   Тип: {task['action_type']}")
        print(f"   Статус: {task['status']}")

        if task["status"] == "needs_review":
            print("   ВНИМАНИЕ: задача требует проверки")
        if task["status"] == "waiting":
            print("   Ожидание ответа: Дмитрий свою часть сделал")

        print(
            f"   Ответственный: "
            f"{task['responsible'] or 'Не определён'}"
        )
        print(f"   Срок: {format_date(task['deadline'])}")
        print(
            f"   Дата источника: "
            f"{format_date(task['source_message_date'])}"
        )
        print(f"   Суть: {task['summary'] or 'Не указана'}")


def print_report():
    total_started = time.perf_counter()

    conversations = get_conversations()

    waiting = [
        item for item in conversations
        if item["status"] == "ВХОДЯЩЕЕ ПОСЛЕДНЕЕ"
    ]

    answered = [
        item for item in conversations
        if item["status"] == "ТВОЙ ОТВЕТ ПОСЛЕДНИЙ"
    ]

    print("\n" + "=" * 75)
    print("ОТЧЁТ ПО ПЕРЕПИСКАМ")
    print("=" * 75)

    print(f"Всего переписок: {len(conversations)}")
    print(f"Последнее письмо входящее: {len(waiting)}")
    print(f"Последнее письмо отправлено тобой: {len(answered)}")

    print("\n--- ПОСЛЕДНЕЕ ПИСЬМО ВХОДЯЩЕЕ ---")

    for number, item in enumerate(waiting[:REPORT_LIMIT], start=1):
        latest = item["latest"]

        print(
            f"{number}. [{format_date(latest['message_date'])}] "
            f"{item['subject']}"
        )

        print(
            f"   От: {latest['sender'] or 'Неизвестен'}"
            f" | Папка: {latest['folder_name']}"
            f" | Писем: {item['incoming_count']} вход. / "
            f"{item['sent_count']} исх."
        )

    print("\n--- ПОСЛЕДНИЙ ОТВЕТ ОТПРАВЛЕН ТОБОЙ ---")

    for number, item in enumerate(answered[:REPORT_LIMIT], start=1):
        latest = item["latest"]

        print(
            f"{number}. [{format_date(latest['message_date'])}] "
            f"{item['subject']}"
        )

        print(
            f"   Кому: {latest['recipients'] or 'Не указаны'}"
            f" | Писем: {item['incoming_count']} вход. / "
            f"{item['sent_count']} исх."
        )

    print_duration(
        "формирование отчёта",
        time.perf_counter() - total_started,
    )


def print_database_statistics():
    started = time.perf_counter()

    with get_db_connection() as connection:
        incoming = connection.execute("""
            SELECT COUNT(*) FROM emails
            WHERE direction = 'incoming'
        """).fetchone()[0]

        sent = connection.execute("""
            SELECT COUNT(*) FROM emails
            WHERE direction = 'sent'
        """).fetchone()[0]

        states = connection.execute("""
            SELECT direction, COUNT(*)
            FROM sync_state
            GROUP BY direction
        """).fetchall()

        analysis_results_count = connection.execute("""
            SELECT COUNT(*) FROM analysis_results
        """).fetchone()[0]

    print("\nБаза данных:")
    print(f"Входящих писем: {incoming}")
    print(f"Отправленных писем: {sent}")
    print(f"Сохранено результатов анализа: {analysis_results_count}")
    print(f"Файл: {DB_PATH}")

    print("\nКонтрольные точки синхронизации:")

    if states:
        for state in states:
            print(f"  {state[0]}: {state[1]} папок")
    else:
        print("  Пока отсутствуют")

    print_duration(
        "получение статистики базы",
        time.perf_counter() - started,
    )


def debug_print_problem_threads():
    import sqlite3
    import json

    db_path = DB_PATH

    subjects = [
        "пролонгация договора с Солво",
        "ОЖК_о пролонгации",
        "рейс 3462",
        "вопрос возвратов ОЖК",
    ]

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    try:
        print("\n" + "=" * 100)
        print("ДИАГНОСТИКА ПЕРЕПИСОК")
        print("=" * 100)

        # Сначала показываем структуру таблиц, чтобы не предполагать
        # названия полей, если схема базы отличается.
        for table in (
            "emails",
            "conversation_analysis",
            "conversation_tasks",
            "analysis_results",
        ):
            columns = conn.execute(
                f"PRAGMA table_info({table})"
            ).fetchall()

            print(f"\nТаблица {table}:")
            print(", ".join(row["name"] for row in columns))

        for subject in subjects:
            print("\n\n" + "#" * 100)
            print(f"ПОИСК: {subject}")
            print("#" * 100)

            rows = conn.execute(
                """
                SELECT *
                FROM emails
                WHERE LOWER(subject) LIKE ?
                ORDER BY message_date ASC
                """,
                (f"%{subject.lower()}%",),
            ).fetchall()

            if not rows:
                print("Письма не найдены.")
                continue

            print(f"Найдено писем: {len(rows)}")

            conversation_ids = set()

            for index, row in enumerate(rows, 1):
                data = dict(row)

                print("\n" + "-" * 90)
                print(f"ПИСЬМО {index}")
                print("-" * 90)

                for key, value in data.items():
                    if key.lower() in ("body", "body_text", "text"):
                        continue
                    print(f"{key}: {value}")

                # Текст письма выводим отдельно, не обрезая.
                for body_field in ("body", "body_text", "text"):
                    if data.get(body_field):
                        print(f"\n--- ТЕКСТ ПИСЬМА ({body_field}) ---")
                        print(data[body_field])
                        break

                # Собираем идентификаторы переписок.
                for field in ("conversation_id", "thread_id"):
                    if data.get(field):
                        conversation_ids.add(data[field])

            # Выводим сохранённые результаты анализа.
            for conversation_id in conversation_ids:
                print("\n" + "=" * 90)
                print(f"РЕЗУЛЬТАТЫ АНАЛИЗА: {conversation_id}")
                print("=" * 90)

                for table in (
                    "conversation_analysis",
                    "conversation_tasks",
                    "analysis_results",
                ):
                    columns = {
                        r["name"]
                        for r in conn.execute(
                            f"PRAGMA table_info({table})"
                        ).fetchall()
                    }

                    if "conversation_id" not in columns:
                        continue

                    results = conn.execute(
                        f"""
                        SELECT *
                        FROM {table}
                        WHERE conversation_id = ?
                        """,
                        (conversation_id,),
                    ).fetchall()

                    if results:
                        print(f"\n--- {table} ---")
                        for result in results:
                            print(json.dumps(
                                dict(result),
                                ensure_ascii=False,
                                indent=2,
                                default=str,
                            ))

        print("\n\n" + "=" * 100)
        print("ДИАГНОСТИКА ЗАВЕРШЕНА")
        print("=" * 100)

    finally:
        conn.close()
