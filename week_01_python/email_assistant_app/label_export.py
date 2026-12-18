"""Выгрузка задач для ручной разметки (эталон для оценки качества).

    python -m email_assistant_app.label_export
    python -m email_assistant_app.label_export --count 60 --out data/label_set.csv

Создаёт CSV (UTF-8, разделитель «;», открывается в Excel) и файл с описанием
меток. Откройте CSV, заполните колонку label и сохраните файл как CSV.
Затем запустите оценку: python -m email_assistant_app.eval_status

В выборку попадают задачи трёх видов примерно поровну: в переписке последнее
письмо написал Дмитрий (кандидаты на «ждём ответ»), последнее письмо входящее
(кандидаты на «активна») и задачи, чей статус уже менялся.
"""

import argparse
import csv
import random
import re
import sys
from pathlib import Path

from .analysis import extract_latest_message, html_to_text
from .config import DB_PATH, OPEN_TASK_STATUSES
from .database import (
    format_date,
    get_db_connection,
    get_emails_for_conversation,
    is_auto_reply,
    is_duplicate_task,
)

LABEL_HELP = """Метки для колонки label:

  active     - задача активна: сейчас нужно действовать мне
  waiting    - ждём ответа: я свою часть сделал (ответил, запросил, переслал),
               ответа ещё нет
  completed  - задача выполнена, вопрос закрыт
  cancelled  - задача отменена или потеряла актуальность
  not_mine   - лишняя задача (ошибка извлечения: чужое действие, совет
               другим, пересказ уже выполненного и т.п.)
  duplicate  - дубль другой задачи из этого же файла

Задачи вида «Дождаться ... от ...» - это отслеживание ваших просьб другим.
Если вы действительно просили и ждёте - ставьте waiting (или completed, если
ответ уже получен). Если такой просьбы не было (письмо просто информирует) -
ставьте not_mine.

Можно писать и по-русски: активна, жду, выполнена, отменена, не моя, дубль.
Колонку «подсказка» заполнять не нужно: это лишь догадка по последнему письму.
Если сомневаетесь, оставьте label пустым: такая строка будет пропущена.
"""


def _snippet(email, limit=320):
    text = extract_latest_message(email["body"]) or html_to_text(email["body"]) or ""
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _last_real(emails):
    for email in reversed(emails):
        if not is_auto_reply(email):
            return email
    return emails[-1] if emails else None


def _load_tasks():
    with get_db_connection() as connection:
        return [dict(row) for row in connection.execute("""
            SELECT id, conversation_key, subject, task_title, summary,
                   action_type, status, source_message_date,
                   status_evidence_date, status_evidence_quote
            FROM conversation_tasks
            ORDER BY id
        """).fetchall()]


def build_rows(count, seed):
    tasks = _load_tasks()
    rng = random.Random(seed)
    cache = {}

    def emails_of(key):
        if key not in cache:
            cache[key] = get_emails_for_conversation(key)
        return cache[key]

    buckets = {"last_sent": [], "last_incoming": [], "changed": []}
    for task in tasks:
        emails = emails_of(task["conversation_key"])
        last = _last_real(emails)
        if last is None:
            continue
        if task["status"] in ("waiting", "needs_review", "completed", "cancelled"):
            buckets["changed"].append(task)
        elif last["direction"] == "sent":
            buckets["last_sent"].append(task)
        else:
            buckets["last_incoming"].append(task)

    for bucket in buckets.values():
        rng.shuffle(bucket)

    per_bucket = max(1, count // 3)
    chosen = []
    for bucket in buckets.values():
        chosen.extend(bucket[:per_bucket])

    # Добираем до нужного количества из остатков.
    leftovers = [
        task for bucket in buckets.values() for task in bucket[per_bucket:]
    ]
    rng.shuffle(leftovers)
    chosen.extend(leftovers[: max(0, count - len(chosen))])

    # Не просим размечать явные дубли друг друга: достаточно одного.
    unique = []
    for task in chosen:
        if any(
            other["conversation_key"] == task["conversation_key"]
            and is_duplicate_task(
                other["task_title"], other["action_type"],
                task["task_title"], task["action_type"],
            )
            for other in unique
        ):
            continue
        unique.append(task)

    unique.sort(key=lambda item: (item["conversation_key"], item["id"]))

    rows = []
    for task in unique:
        emails = emails_of(task["conversation_key"])
        last = _last_real(emails)
        hint = "waiting?" if last["direction"] == "sent" else "active?"
        thread = " ⏎ ".join(
            f"[{'Я' if e['direction'] == 'sent' else 'ВХОД'}"
            f"{' авто' if is_auto_reply(e) else ''} "
            f"{format_date(e['message_date'])}] {_snippet(e)}"
            for e in emails[-4:]
        )
        rows.append({
            "task_id": task["id"],
            "label": "",
            "тема": task["subject"] or "",
            "задача": task["task_title"],
            "суть": task["summary"] or "",
            "тип_действия": task["action_type"],
            "статус_в_базе": task["status"],
            "подсказка": hint,
            "основание_статуса": (task["status_evidence_quote"] or "")[:200],
            "дата_основания": format_date(task["status_evidence_date"])
            if task["status_evidence_date"] else "",
            "письма (последние 4)": thread,
        })
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="Выгрузка задач для разметки")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--out", default=str(DB_PATH.with_name("label_set.csv"))
    )
    args = parser.parse_args(argv)

    rows = build_rows(args.count, args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    with open(out, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file, fieldnames=list(rows[0].keys()), delimiter=";"
        )
        writer.writeheader()
        writer.writerows(rows)

    help_path = out.with_name("label_instructions.txt")
    help_path.write_text(LABEL_HELP, encoding="utf-8")

    print(f"Выгружено задач: {len(rows)}")
    print(f"Файл для разметки: {out}")
    print(f"Описание меток:    {help_path}\n")
    print(LABEL_HELP)
    return 0


if __name__ == "__main__":
    sys.exit(main())
