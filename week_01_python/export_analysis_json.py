
import sqlite3
import json
from pathlib import Path
from datetime import datetime

# База данных находится рядом со скриптом
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "email_assistant.db"
OUTPUT_PATH = BASE_DIR / "analysis_json_export.txt"

# Ищем переписки по части темы письма
SEARCH_TERMS = [
    "пролонгация договора с Солво",
    "ОЖК",
    "рейс 3462",
    "вопрос возвратов ОЖК",
]

if not DB_PATH.exists():
    raise FileNotFoundError(f"Не найдена база данных: {DB_PATH}")

# Открываем SQLite строго в режиме чтения
connection = sqlite3.connect(
    f"file:{DB_PATH.as_posix()}?mode=ro",
    uri=True
)
connection.row_factory = sqlite3.Row

try:
    output = []

    output.append("ВЫГРУЗКА JSON АНАЛИЗА ПОЧТЫ")
    output.append(f"Дата: {datetime.now().isoformat()}")
    output.append(f"База: {DB_PATH}")
    output.append("=" * 100)

    for term in SEARCH_TERMS:
        output.append("")
        output.append("#" * 100)
        output.append(f"ПОИСК: {term}")
        output.append("#" * 100)

        conversations = connection.execute(
            """
            SELECT conversation_key, conversation_id, subject
            FROM conversation_analysis
            WHERE subject LIKE ?
            ORDER BY subject
            """,
            (f"%{term}%",)
        ).fetchall()

        if not conversations:
            output.append("Переписки не найдены.")
            continue

        for conversation in conversations:
            key = conversation["conversation_key"]

            output.append("")
            output.append("-" * 100)
            output.append(f"ТЕМА: {conversation['subject']}")
            output.append(f"CONVERSATION_KEY: {key}")
            output.append(f"CONVERSATION_ID: {conversation['conversation_id']}")

            analyses = connection.execute(
                """
                SELECT id, prompt_version, model, response_json,
                       tasks_found, created_at
                FROM analysis_results
                WHERE conversation_key = ?
                ORDER BY created_at DESC
                """,
                (key,)
            ).fetchall()

            output.append("")
            output.append("СОХРАНЁННЫЕ ОТВЕТЫ МОДЕЛИ:")

            if not analyses:
                output.append("Ответы модели не найдены.")
            else:
                for analysis in analyses:
                    output.append("")
                    output.append(
                        f"Analysis ID: {analysis['id']} | "
                        f"Prompt: {analysis['prompt_version']} | "
                        f"Model: {analysis['model']} | "
                        f"Tasks found: {analysis['tasks_found']}"
                    )

                    raw_json = analysis["response_json"]

                    if raw_json:
                        try:
                            parsed = json.loads(raw_json)
                            formatted = json.dumps(
                                parsed,
                                ensure_ascii=False,
                                indent=2
                            )
                            output.append(formatted)
                        except json.JSONDecodeError:
                            output.append("Некорректный JSON:")
                            output.append(raw_json)
                    else:
                        output.append("response_json пустой.")

            # Задачи, которые приложение сохранило
            tasks = connection.execute(
                """
                SELECT id, task_title, summary, action_type,
                       priority, deadline, status, responsible,
                       task_kind, analysis_status, analysis_error
                FROM conversation_tasks
                WHERE conversation_key = ?
                ORDER BY id
                """,
                (key,)
            ).fetchall()

            output.append("")
            output.append("СОХРАНЁННЫЕ ЗАДАЧИ:")

            if not tasks:
                output.append("Задач нет.")
            else:
                for task in tasks:
                    output.append(json.dumps(
                        dict(task),
                        ensure_ascii=False,
                        indent=2
                    ))

    text = "\n".join(output)

    # Ограничение размера файла - 2 МБ
    max_size = 2 * 1024 * 1024
    encoded = text.encode("utf-8")

    if len(encoded) > max_size:
        text = encoded[:max_size].decode("utf-8", errors="ignore")
        text += "\n\nВНИМАНИЕ: файл обрезан по ограничению 2 МБ."

    OUTPUT_PATH.write_text(text, encoding="utf-8")

    print(f"Готово: {OUTPUT_PATH}")
    print(f"Размер: {OUTPUT_PATH.stat().st_size:,} байт")

finally:
    connection.close()
