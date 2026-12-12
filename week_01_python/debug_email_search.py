
import sqlite3
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).with_name("email_assistant.db")
OUTPUT_DIR = Path(__file__).with_name("email_debug")
MAX_FILE_SIZE = 100 * 1024  # 100 КБ


SEARCH_SUBJECTS = [
    "пролонгация договора с Солво",
    "ОЖК_о пролонгации",
    "рейс 3462",
    "вопрос возвратов ОЖК",
]


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def value_to_text(value):
    if value is None:
        return ""
    return str(value)


class FileWriter:
    def __init__(self, directory, max_size):
        self.directory = directory
        self.max_size = max_size
        self.parts = []
        self.current_lines = []
        self.current_size = 0
        self.part_number = 1

    def add(self, text):
        text = str(text)
        encoded_size = len(text.encode("utf-8"))

        if self.current_size + encoded_size > self.max_size:
            self.flush()

        self.current_lines.append(text)
        self.current_size += encoded_size

    def flush(self):
        if not self.current_lines:
            return

        filename = f"debug_{self.part_number:02d}.txt"
        path = self.directory / filename

        path.write_text(
            "".join(self.current_lines),
            encoding="utf-8"
        )

        self.parts.append(path)
        self.part_number += 1
        self.current_lines = []
        self.current_size = 0

    def finish(self):
        self.flush()
        return self.parts


def write_table_schema(writer, connection, table):
    writer.add(f"\n\n{'=' * 80}\n")
    writer.add(f"СТРУКТУРА ТАБЛИЦЫ: {table}\n")
    writer.add(f"{'=' * 80}\n")

    columns = connection.execute(
        f"PRAGMA table_info({quote_identifier(table)})"
    ).fetchall()

    for column in columns:
        writer.add(
            f"{column[1]} | type={column[2]} | "
            f"notnull={column[3]} | default={column[4]} | "
            f"pk={column[5]}\n"
        )

    return [column[1] for column in columns]


def write_rows(writer, connection, table, rows):
    writer.add(f"\nТАБЛИЦА {table}: найдено записей {len(rows)}\n")

    for index, row in enumerate(rows, 1):
        writer.add(f"\n--- {table}, запись {index} ---\n")

        for key in row.keys():
            writer.add(f"{key}:\n")
            writer.add(value_to_text(row[key]))
            writer.add("\n")


def main():
    if not DB_PATH.exists():
        print(f"База данных не найдена: {DB_PATH}")
        return

    OUTPUT_DIR.mkdir(exist_ok=True)

    # Удаляем только старые диагностические файлы этого запуска.
    for old_file in OUTPUT_DIR.glob("debug_*.txt"):
        old_file.unlink()

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    writer = FileWriter(OUTPUT_DIR, MAX_FILE_SIZE)

    try:
        writer.add("ДИАГНОСТИКА ПОЧТОВОГО ПОМОЩНИКА\n")
        writer.add(f"Дата запуска: {datetime.now()}\n")
        writer.add(f"База данных: {DB_PATH}\n")

        tables = connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            ORDER BY name
        """).fetchall()

        table_names = [row["name"] for row in tables]

        writer.add("\n\nТАБЛИЦЫ В БАЗЕ:\n")
        for table in table_names:
            writer.add(f"- {table}\n")

        schemas = {}
        for table in table_names:
            schemas[table] = write_table_schema(
                writer, connection, table
            )

        # Ищем письма по темам, не предполагая заранее
        # точный состав остальных полей таблицы.
        if "emails" not in table_names:
            writer.add("\nОШИБКА: таблица emails не найдена.\n")
        else:
            email_columns = schemas["emails"]

            if "subject" not in email_columns:
                writer.add(
                    "\nОШИБКА: в emails нет поля subject.\n"
                )
            else:
                subject_col = quote_identifier("subject")

                for phrase in SEARCH_SUBJECTS:
                    writer.add(f"\n\n{'#' * 80}\n")
                    writer.add(f"ПОИСК ТЕМЫ: {phrase}\n")
                    writer.add(f"{'#' * 80}\n")

                    sql = (
                        f"SELECT * FROM emails "
                        f"WHERE {subject_col} LIKE ?"
                    )

                    matches = connection.execute(
                        sql, (f"%{phrase}%",)
                    ).fetchall()

                    writer.add(
                        f"Совпадений: {len(matches)}\n"
                    )

                    # Собираем все идентификаторы переписок,
                    # чтобы получить контекст всей цепочки писем.
                    conversation_ids = set()

                    if "conversation_id" in email_columns:
                        for row in matches:
                            if row["conversation_id"]:
                                conversation_ids.add(
                                    row["conversation_id"]
                                )

                    full_rows = list(matches)

                    if conversation_ids:
                        placeholders = ",".join(
                            "?" for _ in conversation_ids
                        )

                        sql = (
                            f"SELECT * FROM emails "
                            f"WHERE conversation_id IN ({placeholders})"
                        )

                        if "message_date" in email_columns:
                            sql += " ORDER BY message_date"

                        full_rows = connection.execute(
                            sql, tuple(conversation_ids)
                        ).fetchall()

                    write_rows(
                        writer, connection, "emails", full_rows
                    )

                    # Ищем связанные записи в таблицах анализа и задач.
                    for table in [
                        "conversation_analysis",
                        "conversation_tasks",
                        "analysis_results",
                    ]:
                        if table not in table_names:
                            continue

                        columns = schemas[table]
                        search_columns = [
                            col for col in (
                                "conversation_id", "thread_id"
                            )
                            if col in columns
                        ]

                        if not search_columns:
                            continue

                        found = {}

                        for row in connection.execute(
                            f"SELECT * FROM {quote_identifier(table)}"
                        ):
                            for col in search_columns:
                                if (
                                    row[col] is not None
                                    and str(row[col]) in {
                                        str(x) for x in conversation_ids
                                    }
                                ):
                                    found[row["rowid"] if "rowid" in row.keys()
                                          else id(row)] = row

                        write_rows(
                            writer, connection, table,
                            list(found.values())
                        )

        parts = writer.finish()

    finally:
        connection.close()

    print("\nДиагностика завершена.")
    print(f"Папка с файлами: {OUTPUT_DIR}")
    print(f"Создано файлов: {len(parts)}")

    for path in parts:
        print(f"{path.name}: {path.stat().st_size} байт")


if __name__ == "__main__":
    main()
