"""Оценка качества определения статуса задач по ручной разметке.

    python -m email_assistant_app.eval_status
    python -m email_assistant_app.eval_status --mode per_task --mode batch --repeat 2
    python -m email_assistant_app.eval_status --baseline-only

Скрипт ничего не пишет в рабочую базу и не обращается к Exchange: он читает
письма из базы, спрашивает модель о статусе каждой размеченной задачи (через
тот же код, что и основной анализ) и сравнивает ответ с вашей меткой.

Задачи всегда проверяются с исходным статусом «активная», чтобы результат не
зависел от того, что модель решила в прошлых прогонах.

Что выводится:
  * точность по каждому варианту (режим, файл промпта);
  * матрица ошибок: что было на самом деле и что ответила система;
  * список расхождений с цитатой и причиной модели;
  * стабильность при --repeat N (доля задач с одинаковым ответом во всех
    прогонах);
  * для сравнения - базовые варианты без модели: «все активные» и «если
    последнее письмо моё, то ждём ответ».

Отчёты сохраняются в data/eval_reports/ (JSON и Markdown): их удобно
приносить в чат для разбора.
"""

import argparse
import csv
import json
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from . import analysis
from .config import (
    ANALYSIS_PROMPT_VERSION,
    DB_PATH,
    DEFAULT_PROVIDER,
    OLLAMA_MODEL,
    STATUS_MODE,
)
from .database import (
    get_db_connection,
    get_emails_for_conversation,
    is_auto_reply,
)

STATUS_LABELS = ("active", "waiting", "completed", "cancelled")
EXTRACTION_LABELS = ("not_mine", "duplicate")
DB_TO_LABEL = {
    "new": "active",
    "waiting": "waiting",
    "completed": "completed",
    "cancelled": "cancelled",
    "needs_review": "review",
}
PRED_COLUMNS = ("active", "waiting", "completed", "cancelled", "review")

_ALIASES = (
    ("not_mine", ("not_mine", "не моя", "не мо", "чужая")),
    ("duplicate", ("duplicate", "дубл")),
    ("waiting", ("waiting", "жду", "ждём", "ждем", "ожид")),
    ("completed", ("completed", "выполн", "закрыт", "заверш", "готов")),
    ("cancelled", ("cancelled", "canceled", "отмен")),
    ("active", ("active", "актив")),
)


def normalize_label(raw):
    value = (raw or "").strip().casefold()
    if not value:
        return None
    for label, prefixes in _ALIASES:
        if any(value.startswith(prefix) for prefix in prefixes):
            return label
    return "?"


CONFIDENCE_RANK = {"низкая": 0, "средняя": 1, "высокая": 2}


def load_labels(path, min_confidence=None):
    """Читает разметку. Если в файле есть колонка «уверенность» и задан
    min_confidence (низкая/средняя/высокая), строки с меньшей уверенностью
    пропускаются."""
    labels = {}
    unknown = []
    threshold = CONFIDENCE_RANK.get((min_confidence or "").casefold())
    with open(path, encoding="utf-8-sig", newline="") as file:
        # Разделитель определяем по строке заголовка: в тексте писем много
        # запятых, а Excel с русской локалью сохраняет CSV через «;».
        header = file.readline()
        file.seek(0)
        delimiter = ";" if header.count(";") >= header.count(",") else ","
        for row in csv.DictReader(file, delimiter=delimiter):
            label = normalize_label(row.get("label"))
            if label is None:
                continue
            if threshold is not None:
                rank = CONFIDENCE_RANK.get(
                    (row.get("уверенность") or "").strip().casefold())
                if rank is not None and rank < threshold:
                    continue
            try:
                task_id = int(row["task_id"])
            except (KeyError, ValueError):
                continue
            if label == "?":
                unknown.append((task_id, row.get("label")))
                continue
            labels[task_id] = label
    return labels, unknown


def fetch_tasks(task_ids):
    """Задачи с принудительным статусом 'new' (исходное состояние)."""
    if not task_ids:
        return {}
    placeholders = ", ".join("?" for _ in task_ids)
    with get_db_connection() as connection:
        rows = connection.execute(f"""
            SELECT id, conversation_key, subject, task_title, summary,
                   action_type, task_origin, source_message_date
            FROM conversation_tasks
            WHERE id IN ({placeholders})
        """, list(task_ids)).fetchall()
    tasks = {}
    for row in rows:
        task = dict(row)
        task["status"] = "new"
        tasks[task["id"]] = task
    return tasks


def baseline_predictions(tasks, kind):
    predictions = {}
    cache = {}
    for task in tasks.values():
        if kind == "all_active":
            predictions[task["id"]] = "active"
            continue
        key = task["conversation_key"]
        if key not in cache:
            cache[key] = get_emails_for_conversation(key)
        emails = [e for e in cache[key] if not is_auto_reply(e)] or cache[key]
        predictions[task["id"]] = (
            "waiting" if emails and emails[-1]["direction"] == "sent"
            else "active"
        )
    return predictions


def model_predictions(provider, client, tasks, mode):
    """Прогоняет модель по задачам, сгруппированным по перепискам."""
    by_conversation = defaultdict(list)
    for task in tasks.values():
        by_conversation[task["conversation_key"]].append(task)

    predictions = {}
    details = {}

    for number, (key, conv_tasks) in enumerate(by_conversation.items(), 1):
        emails = get_emails_for_conversation(key)
        if not emails:
            for task in conv_tasks:
                predictions[task["id"]] = "active"
            continue

        thread_text = analysis.build_thread_text(emails)
        subject = conv_tasks[0]["subject"] or "Без темы"

        print(f"  [{number}/{len(by_conversation)}] {subject[:70]}", flush=True)

        accepted, notes, decisions = analysis.determine_status_updates(
            provider, client, subject, thread_text, conv_tasks, emails, mode
        )

        accepted_by_id = {item["task_id"]: item for item in accepted}
        decision_by_id = {item.get("task_id"): item for item in decisions}
        notes_by_id = defaultdict(list)
        for task_id, note in notes:
            notes_by_id[task_id].append(note)

        for task in conv_tasks:
            change = accepted_by_id.get(task["id"])
            predictions[task["id"]] = (
                DB_TO_LABEL.get(change["status"], "active") if change
                else "active"
            )
            decision = decision_by_id.get(task["id"], {})
            details[task["id"]] = {
                "model_status": decision.get("new_status"),
                "reason": decision.get("reason"),
                "quote": (change or {}).get("evidence_quote")
                or decision.get("evidence_quote"),
                "notes": notes_by_id.get(task["id"], []),
            }

    return predictions, details


def score(labels, predictions):
    """Точность и матрица ошибок по задачам со статусными метками."""
    ids = [i for i, label in labels.items()
           if label in STATUS_LABELS and i in predictions]
    confusion = {t: Counter() for t in STATUS_LABELS}
    correct = 0
    for task_id in ids:
        truth, pred = labels[task_id], predictions[task_id]
        confusion[truth][pred] += 1
        correct += truth == pred

    per_class = {}
    for cls in STATUS_LABELS:
        truth_n = sum(confusion[cls].values())
        pred_n = sum(confusion[t][cls] for t in STATUS_LABELS)
        hit = confusion[cls][cls]
        per_class[cls] = {
            "support": truth_n,
            "recall": hit / truth_n if truth_n else None,
            "precision": hit / pred_n if pred_n else None,
        }

    # Мягкая оценка: «Проверить» (review) для задач, которые на самом деле
    # завершены или отменены, считается верным направлением: пользователь
    # увидит задачу в списке проверки и закроет одним кликом.
    lenient = sum(
        1 for i in ids
        if predictions[i] == labels[i]
        or (predictions[i] == "review"
            and labels[i] in ("completed", "cancelled"))
    )

    return {
        "n": len(ids),
        "accuracy": correct / len(ids) if ids else None,
        "lenient_accuracy": lenient / len(ids) if ids else None,
        "confusion": {t: dict(c) for t, c in confusion.items()},
        "per_class": per_class,
    }


def _pct(value):
    return "  -  " if value is None else f"{value * 100:5.1f}%"


def format_report(title, result, labels, predictions, details, tasks):
    lines = [f"## {title}", ""]
    lines.append(
        f"Задач в оценке: {result['n']} | точность: {_pct(result['accuracy'])}"
        f" | с учётом «Проверить»: {_pct(result['lenient_accuracy'])}"
    )
    lines.append("")
    lines.append("Матрица ошибок (строки - как есть на самом деле, "
                 "столбцы - ответ системы):")
    lines.append("")
    lines.append("| истина \\ ответ | " + " | ".join(PRED_COLUMNS) + " |")
    lines.append("|---|" + "---|" * len(PRED_COLUMNS))
    for truth in STATUS_LABELS:
        cells = [str(result["confusion"][truth].get(c, 0)) for c in PRED_COLUMNS]
        lines.append(f"| {truth} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("| класс | примеров | полнота | точность |")
    lines.append("|---|---|---|---|")
    for cls in STATUS_LABELS:
        item = result["per_class"][cls]
        lines.append(
            f"| {cls} | {item['support']} | {_pct(item['recall'])} | "
            f"{_pct(item['precision'])} |"
        )

    wrong = [
        i for i, label in labels.items()
        if label in STATUS_LABELS and i in predictions
        and predictions[i] != label
    ]
    if wrong:
        lines += ["", "Расхождения:", ""]
        for task_id in wrong:
            task = tasks[task_id]
            info = details.get(task_id, {})
            lines.append(
                f"- задача {task_id} «{task['task_title'][:70]}»: "
                f"на самом деле **{labels[task_id]}**, система: "
                f"**{predictions[task_id]}**"
            )
            if info.get("model_status"):
                lines.append(f"  - ответ модели: {info['model_status']}; "
                             f"причина: {info.get('reason')}")
            if info.get("quote"):
                lines.append(f"  - цитата: «{info['quote'][:160]}»")
            for note in info.get("notes", []):
                lines.append(f"  - проверка: {note}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Оценка определения статусов")
    parser.add_argument("--labels", default=str(DB_PATH.with_name("label_set.csv")))
    parser.add_argument("--provider", default=DEFAULT_PROVIDER,
                        choices=("ollama", "gemini"))
    parser.add_argument("--mode", action="append", choices=("per_task", "batch"),
                        help="режим определения статуса; можно несколько раз")
    parser.add_argument("--status-prompt", action="append", default=None,
                        help="файл с альтернативной инструкцией статусов; "
                             "можно несколько раз")
    parser.add_argument("--min-confidence", choices=tuple(CONFIDENCE_RANK),
                        default=None,
                        help="отбросить метки с меньшей уверенностью "
                             "(если в файле есть колонка «уверенность»)")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--limit", type=int, default=0,
                        help="взять только первые N размеченных задач")
    parser.add_argument("--baseline-only", action="store_true",
                        help="только базовые варианты без модели")
    parser.add_argument("--out", default=str(DB_PATH.with_name("eval_reports")))
    args = parser.parse_args(argv)

    labels_path = Path(args.labels)
    if not labels_path.exists():
        print(f"Файл разметки не найден: {labels_path.resolve()}")
        print("Укажите путь через --labels или положите файл в эту папку.")
        return 1

    with open(labels_path, encoding="utf-8-sig", newline="") as file:
        total_rows = max(0, sum(1 for _ in file) - 1)
    print(f"Файл разметки: {labels_path.resolve()} (строк данных: "
          f"{total_rows})")

    labels, unknown = load_labels(args.labels, args.min_confidence)
    for task_id, raw in unknown:
        print(f"Не распознана метка у задачи {task_id}: «{raw}» (пропущена)")

    if args.limit:
        labels = dict(list(labels.items())[: args.limit])

    status_ids = [i for i, label in labels.items() if label in STATUS_LABELS]
    tasks = fetch_tasks(status_ids)
    status_labels = {i: labels[i] for i in status_ids if i in tasks}

    extraction = Counter(labels.values())
    total = len(labels)
    print(f"Размечено задач: {total}")
    print("Распределение меток: " + ", ".join(
        f"{k}={v}" for k, v in sorted(extraction.items())))
    bad = extraction["not_mine"] + extraction["duplicate"]
    if total:
        print(f"Ошибки извлечения (не моя / дубль): {bad} из {total} "
              f"({bad / total * 100:.0f}%)")
    print(f"Для оценки статусов используется задач: {len(status_labels)}\n")

    if not status_labels:
        print("Нет задач со статусными метками (active/waiting/completed/"
              "cancelled).")
        if not labels:
            print("В файле нет ни одной заполненной метки в колонке label. "
                  "Похоже, это неразмеченная выгрузка label_export. Нужен "
                  "размеченный файл label_set_labeled.csv: передайте его "
                  "через --labels \"путь\\label_set_labeled.csv\".")
        elif args.min_confidence:
            print(f"Все метки отброшены фильтром --min-confidence "
                  f"{args.min_confidence}.")
        return 1

    sections = []
    summary = []

    for kind, title in (
        ("all_active", "База: все задачи «активные»"),
        ("last_email", "База: последнее письмо моё -> «ждём ответ»"),
    ):
        predictions = baseline_predictions(tasks, kind)
        result = score(status_labels, predictions)
        sections.append(format_report(title, result, status_labels,
                                      predictions, {}, tasks))
        summary.append((title, result["accuracy"], None,
                        result["lenient_accuracy"]))
        print(f"{title}: точность {_pct(result['accuracy'])}")

    records = []

    if not args.baseline_only:
        client = None
        if args.provider == "ollama":
            analysis.check_ollama()
        else:
            client = analysis.get_gemini_client()

        modes = args.mode or [STATUS_MODE]
        prompt_files = args.status_prompt or [None]

        try:
            for prompt_file in prompt_files:
                if prompt_file:
                    os.environ["STATUS_PROMPT_FILE"] = prompt_file
                else:
                    os.environ.pop("STATUS_PROMPT_FILE", None)

                for mode in modes:
                    variant = f"{mode}" + (
                        f" + {Path(prompt_file).name}" if prompt_file else "")
                    runs = []
                    started = time.perf_counter()
                    for attempt in range(1, args.repeat + 1):
                        print(f"\nВариант «{variant}», прогон "
                              f"{attempt}/{args.repeat}", flush=True)
                        runs.append(model_predictions(
                            args.provider, client, tasks, mode))
                    elapsed = time.perf_counter() - started

                    predictions, details = runs[0]
                    result = score(status_labels, predictions)
                    accuracies = [
                        score(status_labels, run[0])["accuracy"] for run in runs
                    ]
                    stability = None
                    if len(runs) > 1:
                        same = sum(
                            len({run[0][i] for run in runs}) == 1
                            for i in status_labels
                        )
                        stability = same / len(status_labels)

                    title = f"Модель {args.provider}/{OLLAMA_MODEL}: {variant}"
                    sections.append(format_report(
                        title, result, status_labels, predictions,
                        details, tasks))
                    if stability is not None:
                        sections[-1] += (
                            f"\n\nТочность по прогонам: "
                            + ", ".join(_pct(a) for a in accuracies)
                            + f"; стабильность ответов: {_pct(stability)}"
                        )
                    summary.append((title, result["accuracy"], elapsed,
                                    result["lenient_accuracy"]))
                    records.append({
                        "variant": variant,
                        "accuracy": result["accuracy"],
                        "accuracies": accuracies,
                        "stability": stability,
                        "seconds": elapsed,
                        "predictions": {str(k): v for k, v in predictions.items()},
                    })
        finally:
            os.environ.pop("STATUS_PROMPT_FILE", None)
            if client:
                client.close()

    print("\n" + "=" * 70)
    print("ИТОГ")
    for title, accuracy, elapsed, lenient in summary:
        extra = f" | {elapsed / 60:.1f} мин" if elapsed else ""
        print(f"  {_pct(accuracy)} (с «Проверить»: {_pct(lenient)})  "
              f"{title}{extra}")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    md_path = out_dir / f"eval_{stamp}.md"
    json_path = out_dir / f"eval_{stamp}.json"
    header = [
        f"# Оценка определения статусов ({stamp})",
        "",
        f"Версия анализа (код): {ANALYSIS_PROMPT_VERSION}. "
        f"Размечено: {total}, в оценке статусов: {len(status_labels)}. "
        f"Ошибки извлечения (не моя/дубль): {bad}.",
        "",
        "| вариант | точность | с учётом «Проверить» | время |",
        "|---|---|---|---|",
    ] + [
        f"| {t} | {_pct(a)} | {_pct(l)} | "
        f"{'' if e is None else f'{e / 60:.1f} мин'} |"
        for t, a, e, l in summary
    ]
    md_path.write_text("\n\n".join(["\n".join(header)] + sections),
                       encoding="utf-8")
    json_path.write_text(json.dumps({
        "labels": {str(k): v for k, v in status_labels.items()},
        "records": records,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nОтчёт: {md_path}")
    print(f"Данные: {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
