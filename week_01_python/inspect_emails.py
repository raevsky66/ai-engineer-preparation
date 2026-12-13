
import sqlite3
import re
import html
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = Path(__file__).resolve().parent / "email_assistant.db"
REPORT_PATH = Path(__file__).resolve().parent / "inspect_emails_report.txt"

KEYWORDS = [
    "изменения в расширении",
    "запрос получен: изменения в расширении",
    "рейс 3462",
]


def clean_html(value):
    if not value:
        return ""

    text = re.sub(r"(?i)<(br|/p|/div|/tr|/li)[^>]*>", "\n", value)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)

    return text.strip()


def format_date(timestamp):
    if not timestamp:
        return "Дата неизвестна"

    return datetime.fromtimestamp(
        timestamp, timezone.utc
    ).astimezone().strftime("%d.%m.%Y %H:%M:%S")


def main():
    if not DB_PATH.exists():
        print(f"База не найдена: {DB_PATH}")
        return

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        rows = connection.execute("""
            SELECT
                direction,
                item_id,
                folder_name,
                conversation_id,
                subject,
                sender,
                recipients,
                message_date,
                body
            FROM emails
            ORDER BY message_date ASC
        """).fetchall()

        matched = []

        for row in rows:
            subject = (row["subject"] or "").lower()

            if any(keyword in subject for keyword in KEYWORDS):
                matched.append(row)

        report = []

        report.append(f"База: {DB_PATH}")
        report.append(f"Всего писем в базе: {len(rows)}")
        report.append(
            f"Найдено писем по заданным темам: {len(matched)}"
        )

        for number, row in enumerate(matched, 1):
            direction = (
                "ОТПРАВЛЕНО"
                if row["direction"] == "sent"
                else "ПОЛУЧЕНО"
            )

            report.append("\n" + "=" * 100)
            report.append(f"ПИСЬМО №{number}")
            report.append("=" * 100)

            report.append(
                f"Дата:          {format_date(row['message_date'])}"
            )
            report.append(f"Направление:   {direction}")
            report.append(f"Тема:          {row['subject']}")
            report.append(f"Отправитель:   {row['sender']}")
            report.append(f"Получатели:    {row['recipients']}")
            report.append(f"Папка:         {row['folder_name']}")
            report.append(f"Conversation:  {row['conversation_id']}")
            report.append(f"Item ID:       {row['item_id']}")

            report.append("\nТЕКСТ ПИСЬМА:")
            report.append("-" * 100)
            report.append(clean_html(row["body"]))

        report.append("\n" + "=" * 100)
        report.append("КОНЕЦ ОТЧЁТА")

        # Сохраняем полный отчёт в файл UTF-8
        REPORT_PATH.write_text(
            "\n".join(report),
            encoding="utf-8"
        )

        print(f"Всего писем в базе: {len(rows)}")
        print(f"Найдено писем: {len(matched)}")
        print("\nОтчёт сохранён:")
        print(REPORT_PATH)

    finally:
        connection.close()


if __name__ == "__main__":
    main()
