"""Поиск и слияние дублей задач в базе.

Запуск из каталога, где лежит папка email_assistant_app:

    python -m email_assistant_app.dedupe_tasks               # только отчёт
    python -m email_assistant_app.dedupe_tasks --apply       # применить
    python -m email_assistant_app.dedupe_tasks --cross-thread

По умолчанию ничего не меняется: печатается список групп дублей. С --apply
перед изменением создаётся резервная копия базы, в каждой группе остаётся
самая ранняя задача, остальные получают статус «Отменена» с пояснением
«Дубликат задачи N» (их можно вернуть кнопкой «Вернуть в активные»).

--cross-thread дополнительно объединяет задачи из разных переписок с одной и
той же темой (без префиксов RE:/FW:). Полезно, когда одно обсуждение попало
в две переписки (например, исходящее письмо и автоответ системы заявок).
"""

import argparse
import itertools
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime

from .config import DB_PATH, OPEN_TASK_STATUSES
from .database import (
    get_db_connection,
    is_duplicate_task,
    utc_now,
)

_SUBJECT_PREFIX = re.compile(
    r"^\s*(?:re|fw|fwd|отв|ответ|пересл)\s*:\s*", re.IGNORECASE
)


def normalize_subject(subject):
    subject = subject or ""
    while True:
        stripped = _SUBJECT_PREFIX.sub("", subject)
        if stripped == subject:
            break
        subject = stripped
    return re.sub(r"\s+", " ", subject).strip().casefold()


def load_open_tasks():
    placeholders = ", ".join("?" for _ in OPEN_TASK_STATUSES)
    with get_db_connection() as connection:
        return [
            dict(row)
            for row in connection.execute(f"""
                SELECT id, conversation_key, subject, task_title,
                       action_type, status, status_evidence_date,
                       status_evidence_quote
                FROM conversation_tasks
                WHERE status IN ({placeholders})
                ORDER BY id
            """, OPEN_TASK_STATUSES).fetchall()
        ]


def group_duplicates(tasks, cross_thread=False,
                     same_threshold=None, any_threshold=None):
    """Возвращает список групп (списков задач), в каждой 2+ задач."""
    buckets = defaultdict(list)
    for task in tasks:
        if cross_thread:
            subject = normalize_subject(task["subject"])
            key = subject if len(subject) >= 12 else task["conversation_key"]
        else:
            key = task["conversation_key"]
        buckets[key].append(task)

    groups = []
    for bucket in buckets.values():
        parent = {task["id"]: task["id"] for task in bucket}

        def find(item):
            while parent[item] != item:
                parent[item] = parent[parent[item]]
                item = parent[item]
            return item

        for first, second in itertools.combinations(bucket, 2):
            if is_duplicate_task(
                first["task_title"], first["action_type"],
                second["task_title"], second["action_type"],
                same_threshold, any_threshold,
            ):
                parent[find(first["id"])] = find(second["id"])

        clusters = defaultdict(list)
        for task in bucket:
            clusters[find(task["id"])].append(task)

        groups.extend(
            sorted(cluster, key=lambda item: item["id"])
            for cluster in clusters.values()
            if len(cluster) > 1
        )

    groups.sort(key=lambda group: group[0]["id"])
    return groups


def apply_groups(groups):
    now = utc_now().timestamp()
    cancelled = 0

    with get_db_connection() as connection:
        for group in groups:
            keeper = group[0]
            waiting = next(
                (task for task in group if task["status"] == "waiting"), None
            )

            # Если среди дублей есть «ожидание ответа», оно не теряется.
            if waiting is not None and keeper["status"] != "waiting":
                connection.execute("""
                    UPDATE conversation_tasks
                    SET status = 'waiting',
                        status_evidence_date = ?,
                        status_evidence_quote = ?,
                        updated_at = ?
                    WHERE id = ?
                """, (
                    waiting["status_evidence_date"] or now,
                    waiting["status_evidence_quote"],
                    now,
                    keeper["id"],
                ))

            for duplicate in group[1:]:
                connection.execute("""
                    UPDATE conversation_tasks
                    SET status = 'cancelled',
                        status_evidence_date = NULL,
                        status_evidence_quote = ?,
                        updated_at = ?
                    WHERE id = ?
                """, (f"Дубликат задачи {keeper['id']}", now, duplicate["id"]))
                cancelled += 1

    return cancelled


def main(argv=None):
    parser = argparse.ArgumentParser(description="Слияние дублей задач")
    parser.add_argument("--apply", action="store_true",
                        help="применить изменения (по умолчанию только отчёт)")
    parser.add_argument("--cross-thread", action="store_true",
                        help="искать дубли и в разных переписках с одной темой")
    parser.add_argument("--same-threshold", type=float, default=None,
                        help="порог похожести при одинаковом типе действия")
    parser.add_argument("--any-threshold", type=float, default=None,
                        help="порог похожести при любом типе действия")
    args = parser.parse_args(argv)

    tasks = load_open_tasks()
    groups = group_duplicates(
        tasks, args.cross_thread, args.same_threshold, args.any_threshold
    )

    print(f"Открытых задач: {len(tasks)}")
    print(f"Групп дублей: {len(groups)}, "
          f"лишних задач: {sum(len(g) - 1 for g in groups)}\n")

    for group in groups:
        print(f"Оставить: {group[0]['id']} [{group[0]['status']}] "
              f"{group[0]['task_title']}")
        for duplicate in group[1:]:
            print(f"  дубль:  {duplicate['id']} [{duplicate['status']}] "
                  f"{duplicate['task_title']}")
        print(f"  переписка: {group[0]['subject']}")

    if not groups:
        return 0

    if not args.apply:
        print("\nЭто только отчёт. Для применения добавьте --apply.")
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = DB_PATH.with_name(f"{DB_PATH.stem}_backup_{stamp}{DB_PATH.suffix}")
    shutil.copy2(DB_PATH, backup)
    print(f"\nРезервная копия базы: {backup}")

    cancelled = apply_groups(groups)
    print(f"Помечено отменёнными как дубликаты: {cancelled}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
