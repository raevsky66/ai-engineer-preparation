import json
import os
import re
import time
import requests
from bs4 import BeautifulSoup
from google import genai

from .config import (
    ANALYSIS_PROMPT_VERSION,
    DEFAULT_PROVIDER,
    GEMINI_MODEL,
    MAX_ANALYSES_PER_RUN,
    MAX_CHARS_PER_MESSAGE,
    MAX_MESSAGES_PER_CONVERSATION,
    MAX_TOTAL_THREAD_CHARS,
    OLLAMA_CONTEXT,
    OLLAMA_MODEL,
    OLLAMA_RETRIES,
    OLLAMA_RETRY_DELAY,
    OLLAMA_TEMPERATURE,
    OLLAMA_TIMEOUT,
    OLLAMA_URL,
    STATUS_MODE,
)
from .prompts import (
    MODEL_STATUS_TO_DB,
    get_extraction_instruction,
    get_gemini_status_schema,
    get_gemini_task_schema,
    get_ollama_status_schema,
    get_ollama_task_schema,
    get_gemini_single_status_schema,
    get_ollama_single_status_schema,
    get_status_instruction,
    get_status_instruction_single,
)
from .database import (
    apply_status_updates,
    format_date,
    get_known_tasks_for_conversation,
    is_auto_reply,
    revert_stale_waiting,
    get_emails_for_conversation,
    get_open_tasks_for_conversation,
    get_pending_conversations,
    save_analysis_result,
    save_conversation_tasks,
    mark_analysis_completed,
    mark_analysis_error,
    mark_analysis_skipped,
    parse_datetime,
    print_duration,
    utc_now,
)


def extract_latest_message(body_html):
    if not body_html:
        return ""

    soup = BeautifulSoup(str(body_html), "html.parser")

    for tag in soup(["style", "script", "head"]):
        tag.decompose()

    quote_selectors = [
        "blockquote",
        "#divRplyFwdMsg",
        ".gmail_quote",
        ".yahoo_quoted",
    ]

    for selector in quote_selectors:
        for tag in soup.select(selector):
            tag.decompose()

    text = soup.get_text(separator="\n", strip=True)

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    separators = [
        r"^-{2,}\s*Original Message\s*-{2,}$",
        r"^-{2,}\s*Исходное сообщение\s*-{2,}$",
        r"^From\s*:.*$",
        r"^От\s*:.*$",
        r"^To\s*:.*$",
        r"^Кому\s*:.*$",
        r"^Cc\s*:.*$",
        r"^Копия\s*:.*$",
        r"^Sent\s*:.*$",
        r"^Отправлено\s*:.*$",
        r"^Subject\s*:.*$",
        r"^Тема\s*:.*$",
        r"^-----Original Message-----$",
        r"^В .+писал[аи]?:$",
    ]

    for index, line in enumerate(lines):
        if any(
            re.match(pattern, line, re.IGNORECASE)
            for pattern in separators
        ):
            lines = lines[:index]
            break

    return "\n".join(lines).strip()


def html_to_text(body):
    if not body:
        return ""

    soup = BeautifulSoup(str(body), "html.parser")

    for tag in soup(["style", "script", "head"]):
        tag.decompose()

    return soup.get_text(separator="\n", strip=True)


def build_thread_text(emails):
    if not emails:
        return ""

    candidates = emails[-MAX_MESSAGES_PER_CONVERSATION:]

    selected_blocks = []
    total_chars = 0

    for email in reversed(candidates):
        direction = (
            "ОТПРАВЛЕНО ПОЛЬЗОВАТЕЛЕМ"
            if email["direction"] == "sent"
            else "ПОЛУЧЕНО ПОЛЬЗОВАТЕЛЕМ"
        )

        header = (
            f"Дата: {format_date(email['message_date'])}\n"
            f"Направление: {direction}\n"
            f"Отправитель: {email['sender'] or 'Неизвестен'}\n"
            f"Получатели: {email['recipients'] or 'Не указаны'}\n"
            f"Тема: {email['subject'] or 'Без темы'}\n"
            f"Папка: {email['folder_name'] or ''}\n"
            f"Текст:\n"
        )

        body = extract_latest_message(email["body"])

        if not body:
            body = html_to_text(email["body"])

        body = body.strip()

        remaining = MAX_TOTAL_THREAD_CHARS - total_chars
        body_budget = min(
            MAX_CHARS_PER_MESSAGE,
            remaining - len(header) - 40,
        )

        if body_budget <= 0:
            break

        truncated = len(body) > body_budget

        if truncated:
            body = body[:body_budget] + "\n[Текст сокращён]"

        block = header + body + "\n\n"

        selected_blocks.append(block)
        total_chars += len(block)

        if truncated or total_chars >= MAX_TOTAL_THREAD_CHARS:
            break

    selected_blocks.reverse()

    omitted = len(emails) - len(selected_blocks)

    prefix = ""

    if omitted > 0:
        prefix = (
            f"[ВНИМАНИЕ: в переписке {len(emails)} сообщений. "
            f"Часть старых сообщений не включена в анализ.]\n\n"
        )

    return prefix + "".join(selected_blocks)


def get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "Не найдена переменная окружения GEMINI_API_KEY. "
            "Проверь настройки Windows и перезапусти терминал."
        )

    return genai.Client(api_key=api_key)


def _normalize_text(value):
    return re.sub(r"\s+", " ", value or "").strip().casefold()


def _gemini_generate_json(client, system_instruction, schema, prompt):
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config={
            "system_instruction": system_instruction,
            "response_mime_type": "application/json",
            "response_json_schema": schema,
            "temperature": 0.2,
        },
    )

    if not response.text:
        raise RuntimeError("Gemini вернул пустой ответ.")

    raw_response = response.text

    try:
        return json.loads(raw_response), raw_response
    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"Gemini вернул некорректный JSON: {error}"
        ) from error


def check_ollama():
    response = requests.get(
        f"{OLLAMA_URL}/api/tags",
        timeout=5,
    )
    response.raise_for_status()

    models = [
        item["name"]
        for item in response.json().get("models", [])
    ]

    if not any(
        name == OLLAMA_MODEL
        or name.startswith(OLLAMA_MODEL + ":")
        for name in models
    ):
        raise RuntimeError(
            f"Модель {OLLAMA_MODEL} не найдена в Ollama. "
            f"Доступные модели: {', '.join(models) or 'нет'}"
        )


def _ollama_generate_json(system_instruction, schema, prompt, label):
    """Один структурированный запрос к Ollama с повторами при сбоях."""
    num_predict = 4096

    payload = {
        "model": OLLAMA_MODEL,
        "system": system_instruction,
        "prompt": prompt,
        "format": schema,
        "stream": False,
        # Qwen3 в режиме рассуждений может думать несколько минут до
        # ответа. Для структурированного извлечения нужен прямой ответ.
        "think": False,
        "options": {
            "num_ctx": OLLAMA_CONTEXT,
            "temperature": OLLAMA_TEMPERATURE,
            "num_predict": num_predict,
        },
    }

    last_error = None

    for attempt in range(1, OLLAMA_RETRIES + 1):
        try:
            response = requests.post(
                f"{OLLAMA_URL}/api/generate",
                json=payload,
                timeout=OLLAMA_TIMEOUT,
            )

            response.raise_for_status()

            data = response.json()
            raw_response = data.get("response", "")

            if not raw_response:
                raise RuntimeError("Ollama вернула пустой ответ.")

            # Если запрос не помещается в окно контекста, Ollama молча
            # обрезает его с начала, то есть теряются инструкции.
            prompt_tokens = data.get("prompt_eval_count")
            if prompt_tokens:
                print(
                    f"  [{label}] токенов в запросе: "
                    f"{prompt_tokens} из {OLLAMA_CONTEXT}",
                    flush=True,
                )
                if prompt_tokens >= OLLAMA_CONTEXT - 100:
                    print(
                        f"  ВНИМАНИЕ [{label}]: запрос занимает почти всё "
                        f"окно контекста, возможна обрезка инструкций. "
                        f"Увеличь OLLAMA_CONTEXT или сократи "
                        f"MAX_TOTAL_THREAD_CHARS.",
                        flush=True,
                    )

            try:
                return json.loads(raw_response), raw_response
            except json.JSONDecodeError as error:
                raise RuntimeError(
                    f"Ollama вернула некорректный JSON: {error}"
                ) from error

        except (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
        ) as error:
            last_error = error

        except requests.exceptions.HTTPError as error:
            last_error = error

            status_code = (
                error.response.status_code
                if error.response is not None
                else None
            )

            # Повторяем только временные серверные ошибки.
            if status_code not in (429, 500, 502, 503, 504):
                raise

        if attempt < OLLAMA_RETRIES:
            delay = OLLAMA_RETRY_DELAY * attempt

            print(
                f"Временная ошибка Ollama "
                f"(попытка {attempt}/{OLLAMA_RETRIES}): "
                f"{type(last_error).__name__}: {last_error}",
                flush=True,
            )

            print(f"Повтор через {delay} сек...", flush=True)

            time.sleep(delay)

    raise RuntimeError(
        f"Ollama не ответила после {OLLAMA_RETRIES} попыток. "
        f"Последняя ошибка: "
        f"{type(last_error).__name__}: {last_error}"
    ) from last_error


# ============================================================
# ШАГ 1. ИЗВЛЕЧЕНИЕ НОВЫХ ЗАДАЧ
# ============================================================

KNOWN_STATUS_LABELS = {
    "new": "открыта",
    "needs_review": "открыта, требует проверки",
    "waiting": "открыта, ожидает ответа",
    "completed": "завершена",
    "cancelled": "отменена",
}


def build_extraction_prompt(subject, thread_text, known_tasks):
    prompt = (
        f"ТЕМА ПЕРЕПИСКИ:\n{subject}\n\n"
        f"ПЕРЕПИСКА:\n{thread_text}"
    )

    if known_tasks:
        lines = [
            f"- [{KNOWN_STATUS_LABELS.get(task['status'], task['status'])}] "
            f"{task['task_title']}"
            for task in known_tasks
        ]
        prompt += (
            "\n\nУЖЕ СОХРАНЁННЫЕ ЗАДАЧИ ЭТОЙ ПЕРЕПИСКИ "
            "(не создавай их повторно):\n" + "\n".join(lines)
        )

    return prompt


def analyze_thread_for_tasks(provider, client, subject, thread_text, known_tasks):
    if not thread_text.strip():
        return {"tasks": []}, ""

    prompt = build_extraction_prompt(subject, thread_text, known_tasks)

    if provider == "ollama":
        result, raw = _ollama_generate_json(
            get_extraction_instruction(),
            get_ollama_task_schema(),
            prompt,
            "задачи",
        )
    else:
        result, raw = _gemini_generate_json(
            client,
            get_extraction_instruction(),
            get_gemini_task_schema(),
            prompt,
        )

    validate_analysis_result(result)

    return result, raw


def validate_analysis_result(result):
    if not isinstance(result, dict):
        raise RuntimeError("Ответ модели должен быть JSON-объектом.")

    tasks = result.get("tasks")

    if not isinstance(tasks, list):
        raise RuntimeError("В ответе модели отсутствует массив tasks.")

    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise RuntimeError(
                f"Элемент tasks[{index}] должен быть объектом."
            )

        if not isinstance(task.get("task_title"), str):
            raise RuntimeError(
                f"В tasks[{index}] отсутствует строковое поле task_title."
            )

        for field in (
            "summary",
            "task_kind",
            "task_origin",
            "action_type",
            "priority",
            "responsible",
        ):
            if not isinstance(task.get(field), str):
                task[field] = ""

        for field in ("deadline", "source_message_date"):
            if task.get(field) is not None and not isinstance(
                task[field], str
            ):
                task[field] = None


# ============================================================
# ШАГ 2. ОПРЕДЕЛЕНИЕ СТАТУСА СОХРАНЁННЫХ ЗАДАЧ
# ============================================================

def _last_real_email(emails):
    """Последнее письмо переписки, не считая автоответов."""
    for email in reversed(emails):
        if not is_auto_reply(email):
            return email
    return emails[-1]


def _last_email_line(emails):
    last = _last_real_email(emails)
    direction = (
        "ОТПРАВЛЕНО ПОЛЬЗОВАТЕЛЕМ (написал Дмитрий)"
        if last["direction"] == "sent"
        else "ПОЛУЧЕНО ПОЛЬЗОВАТЕЛЕМ (написали Дмитрию)"
    )
    return f"{direction}, {format_date(last['message_date'])}"


def _task_payload(task):
    return {
        "task_id": task["id"],
        "task_title": task["task_title"],
        "summary": task["summary"],
        "action_type": task["action_type"],
        "task_origin": (
            task["task_origin"] if "task_origin" in task.keys() else None
        ),
        "current_status": (
            "waiting" if task["status"] == "waiting" else "active"
        ),
        "created_from_message_date": format_date(
            task["source_message_date"]
        ),
    }


def build_status_prompt(subject, thread_text, open_tasks, emails):
    """Запрос на все открытые задачи переписки сразу (режим batch)."""
    return (
        f"ТЕМА ПЕРЕПИСКИ:\n{subject}\n\n"
        f"ПЕРЕПИСКА:\n{thread_text}\n\n"
        f"ПОСЛЕДНЕЕ ПИСЬМО В ПЕРЕПИСКЕ (не считая автоответов): "
        f"{_last_email_line(emails)}\n\n"
        f"СОХРАНЁННЫЕ ЗАДАЧИ (используй только эти task_id):\n"
        + json.dumps(
            [_task_payload(task) for task in open_tasks],
            ensure_ascii=False,
        )
    )


def build_single_status_prompt(subject, thread_text, task, emails):
    """Запрос на одну задачу (режим per_task).

    Общая часть (тема и переписка) идёт первой и одинакова для всех задач
    переписки, а задача - в самом конце. Благодаря этому Ollama может
    переиспользовать уже обработанное начало запроса из кэша.
    """
    return (
        f"ТЕМА ПЕРЕПИСКИ:\n{subject}\n\n"
        f"ПЕРЕПИСКА:\n{thread_text}\n\n"
        f"ПОСЛЕДНЕЕ ПИСЬМО В ПЕРЕПИСКЕ (не считая автоответов): "
        f"{_last_email_line(emails)}\n\n"
        f"ЗАДАЧА ДЛЯ ПРОВЕРКИ:\n"
        + json.dumps(_task_payload(task), ensure_ascii=False)
    )


def analyze_task_statuses(provider, client, subject, thread_text, open_tasks, emails):
    prompt = build_status_prompt(subject, thread_text, open_tasks, emails)

    if provider == "ollama":
        result, raw = _ollama_generate_json(
            get_status_instruction(),
            get_ollama_status_schema([task["id"] for task in open_tasks]),
            prompt,
            "статусы",
        )
    else:
        result, raw = _gemini_generate_json(
            client,
            get_status_instruction(),
            get_gemini_status_schema(),
            prompt,
        )

    if not isinstance(result, dict) or not isinstance(
        result.get("updates"), list
    ):
        raise RuntimeError("В ответе модели отсутствует массив updates.")

    return result, raw


SINGLE_STATUS_VALUES = (
    "no_change", "active", "waiting", "completed", "cancelled",
)


def analyze_single_task_status(provider, client, subject, thread_text, task, emails):
    prompt = build_single_status_prompt(subject, thread_text, task, emails)

    if provider == "ollama":
        result, raw = _ollama_generate_json(
            get_status_instruction_single(),
            get_ollama_single_status_schema(),
            prompt,
            f"статус задачи {task['id']}",
        )
    else:
        result, raw = _gemini_generate_json(
            client,
            get_status_instruction_single(),
            get_gemini_single_status_schema(),
            prompt,
        )

    if not isinstance(result, dict) or (
        result.get("new_status") not in SINGLE_STATUS_VALUES
    ):
        raise RuntimeError("В ответе модели отсутствует допустимый new_status.")

    return result, raw


def determine_status_updates(provider, client, subject, thread_text,
                             open_tasks, emails, mode=None):
    """Спрашивает у модели статусы открытых задач и проверяет ответы.

    Ничего не записывает в базу: возвращает (принятые, заметки, решения).
    Решения - сырые ответы модели по каждой задаче (для лога и отчётов).
    Используется и основным циклом анализа, и скриптом оценки качества.
    """
    mode = mode or STATUS_MODE

    if mode == "batch":
        result, _raw = analyze_task_statuses(
            provider, client, subject, thread_text, open_tasks, emails
        )
        decisions = [
            item for item in result["updates"] if isinstance(item, dict)
        ]
        updates = decisions
    else:
        decisions = []
        updates = []
        for task in open_tasks:
            result, _raw = analyze_single_task_status(
                provider, client, subject, thread_text, task, emails
            )
            decision = {"task_id": task["id"], **result}
            decisions.append(decision)
            if result["new_status"] != "no_change":
                updates.append(decision)

    accepted, notes = validate_status_updates(updates, emails, open_tasks)
    return accepted, notes, decisions


# Подтверждающие слова используются как подсказка, а не как запрет:
# если цитата не похожа на подтверждение, задача не теряется молча,
# а переходит в статус «Проверить» (needs_review).
COMPLETED_PATTERNS = {
    "ответить": re.compile(
        r"\b(?:ответил[аио]?|отвечаю|направил[аи]? ответ|"
        r"предоставил[аи]? информацию|сообщил[аи]?|"
        r"отправил[аи]?|отправлен[аоы]?)\b",
        re.IGNORECASE,
    ),
    "согласовать": re.compile(
        r"\b(?:согласен|согласна|согласны|согласовано|согласовал[аи]?|"
        r"утверждаю|утвержден[аоы]?|одобряю|одобрен[аоы]?|"
        r"давайте подписывать|подписываем|принято)\b",
        re.IGNORECASE,
    ),
    "проверить": re.compile(
        r"\b(?:проверил[аи]?|проверено|проверка завершена|"
        r"сверил[аи]?|подтверждаю)\b",
        re.IGNORECASE,
    ),
    "проконтролировать": re.compile(
        r"\b(?:отч[её]т получен|результат подтвержд[её]н|"
        r"выполнено|сделано|исправлено|готово|"
        r"контроль завершен|контроль завершён)\b",
        re.IGNORECASE,
    ),
}

GENERAL_COMPLETION = re.compile(
    r"\b(?:выполнил[аи]?|выполнено|сделал[аи]?|сделано|"
    r"исправил[аи]?|исправлен[аоы]?|поправил[аи]?|поправлен[аоы]?|"
    r"устранил[аи]?|устранен[аоы]?|решил[аи]?|решено|решена|"
    r"закрыл[аи]?|закрыто|закрыта|готово|"
    r"провед[её]н[аоы]?|провел[аи]?|успешно|"
    r"подписал[аи]?|подписано|обновил[аи]?|обновлено|запустил[аи]?|"
    r"запущено|создал[аи]?|подключил[аи]?|доступ предоставлен|"
    r"оплатил[аи]?|оплачен[аоы]?|"
    r"всё работает|все работает|вопрос решен|вопрос решён|"
    r"проблема решена|complete|completed|done|fixed|resolved|"
    r"closed|approved)\b",
    re.IGNORECASE,
)

CANCELLATION = re.compile(
    r"\b(?:отменен[аоы]?|отменил[аи]?|отменили|аннулирован[аоы]?|"
    r"снята|сняты|неактуально|неактуальна|больше не требуется|"
    r"больше не нужен|больше не нужна|задача снята|отказались|"
    r"cancelled|canceled|no longer needed)\b",
    re.IGNORECASE,
)

NEGATION_OR_FUTURE = re.compile(
    r"\b(?:не|пока|ещё не|еще не|будет|буду|планирую|собираюсь|"
    r"нужно|надо|необходимо|требуется|когда|пожалуйста)\b",
    re.IGNORECASE,
)


def validate_status_updates(updates, emails, open_tasks):
    """Проверяет обновления статусов и готовит их к сохранению.

    Возвращает (принятые, заметки). Принятые - список словарей для
    apply_status_updates. Заметки - список (task_id, текст) для лога.

    Жёстко отклоняются только некорректные обновления: неизвестный ID,
    цитата, которой нет в письмах, либо «ожидание ответа», когда последнее
    письмо переписки (не считая автоответов) написано не Дмитрием.
    Для «ожидания ответа» основанием служит последнее письмо Дмитрия: это
    структурный факт, поэтому неточная цитата модели его не отменяет.
    Закрытие без явного подтверждающего слова не теряется: задача получает
    статус «Проверить».
    """
    tasks_by_id = {task["id"]: task for task in open_tasks}

    messages = []
    for email in emails:
        text = (
            extract_latest_message(email["body"])
            or html_to_text(email["body"])
            or ""
        ).strip()
        messages.append({
            "text": text,
            "body": _normalize_text(text),
            "date": email["message_date"],
            "direction": email["direction"],
            "auto": is_auto_reply(email),
        })

    real_messages = [m for m in messages if not m["auto"]]
    last_real = real_messages[-1] if real_messages else None

    accepted = []
    notes = []
    seen_ids = set()

    for update in updates:
        if not isinstance(update, dict):
            continue

        task_id = update.get("task_id")
        task = tasks_by_id.get(task_id)

        if task is None:
            notes.append((task_id, "ID нет среди открытых задач"))
            continue

        if task_id in seen_ids:
            continue
        seen_ids.add(task_id)

        db_status = MODEL_STATUS_TO_DB.get(update.get("new_status"))

        if db_status is None:
            notes.append((task_id, "недопустимый статус"))
            continue

        current = task["status"]

        # Статус не меняется: ничего делать не нужно.
        if db_status == current or (
            db_status == "new" and current == "new"
        ):
            continue

        quote_raw = (update.get("evidence_quote") or "").strip()
        quote = _normalize_text(quote_raw)

        candidates = (
            [m for m in messages if quote in m["body"]]
            if len(quote) >= 4
            else []
        )

        evidence_date = parse_datetime(update.get("evidence_message_date"))

        if evidence_date is not None:
            near = [
                m for m in candidates
                if m["date"] is not None
                and abs(float(m["date"]) - evidence_date) <= 24 * 60 * 60
            ]
            if near:
                candidates = near

        if db_status == "waiting":
            if last_real is None or last_real["direction"] != "sent":
                notes.append((
                    task_id,
                    "ожидание ответа невозможно: последнее письмо "
                    "в переписке не от Дмитрия",
                ))
                continue

            evidence = last_real
            if not (quote and quote in evidence["body"]):
                quote_raw = evidence["text"][:200]

        else:
            if not candidates:
                notes.append((task_id, "цитата не найдена в письмах"))
                continue

            # Если цитата встречается в нескольких письмах, берём позднее.
            evidence = candidates[-1]

            if db_status == "completed":
                specific = COMPLETED_PATTERNS.get(task["action_type"])
                supported = bool(
                    (specific and specific.search(quote))
                    or GENERAL_COMPLETION.search(quote)
                )
                if supported and NEGATION_OR_FUTURE.search(quote):
                    supported = False
                if not supported:
                    notes.append((
                        task_id,
                        "в цитате нет явного подтверждения завершения, "
                        "задача помечена «Проверить»",
                    ))
                    db_status = "needs_review"

            elif db_status == "cancelled":
                if not CANCELLATION.search(quote):
                    notes.append((
                        task_id,
                        "в цитате нет явного подтверждения отмены, "
                        "задача помечена «Проверить»",
                    ))
                    db_status = "needs_review"

        if db_status == current:
            continue

        accepted.append({
            "task_id": task_id,
            "status": db_status,
            "evidence_date": evidence["date"],
            "evidence_quote": quote_raw[:300],
            "old_status": current,
            "title": task["task_title"],
        })

    return accepted, notes


def select_provider():
    print("\nВыбор модели для анализа почты:")
    print(f"1. Ollama - {OLLAMA_MODEL} (локально)")
    print(f"2. Gemini - {GEMINI_MODEL} (облако)")

    choice = input(
        f"Твой выбор [{1 if DEFAULT_PROVIDER == 'ollama' else 2}]: "
    ).strip()

    if choice == "":
        choice = "1" if DEFAULT_PROVIDER == "ollama" else "2"

    if choice == "1":
        print(f"\nВыбрана Ollama: {OLLAMA_MODEL}")
        check_ollama()
        print("Ollama доступна.")
        return "ollama"

    if choice == "2":
        print(f"\nВыбрана Gemini: {GEMINI_MODEL}")
        return "gemini"

    raise ValueError("Неверный выбор модели.")


STATUS_NAMES = {
    "new": "активная",
    "needs_review": "проверить",
    "waiting": "ожидание ответа",
    "completed": "завершена",
    "cancelled": "отменена",
}


def analyze_pending_conversations(provider):
    print("\n" + "=" * 75)
    print(f"АНАЛИЗ ПЕРЕПИСОК: {provider.upper()}")
    print("=" * 75)

    pending_total = len(get_pending_conversations())

    pending = get_pending_conversations(
        limit=MAX_ANALYSES_PER_RUN
    )

    print(f"Переписок в очереди: {pending_total}")
    print(f"Лимит текущего запуска: {MAX_ANALYSES_PER_RUN}")
    print(f"Будет обработано: {len(pending)}")
    print(f"Версия анализа: {ANALYSIS_PROMPT_VERSION}")

    if not pending:
        print("Нет переписок для анализа.")
        return 0

    client = None

    if provider == "gemini":
        client = get_gemini_client()

    model_name = (
        OLLAMA_MODEL if provider == "ollama"
        else GEMINI_MODEL
    )

    total_started = time.perf_counter()

    completed = 0
    failed = 0
    skipped = 0
    total_tasks = 0
    total_status_changes = 0

    try:
        for number, item in enumerate(pending, start=1):
            conversation_key = item["conversation_key"]
            subject = item["subject"] or "Без темы"

            print("\n" + "-" * 75)
            print(
                f"[{number}/{len(pending)}] {subject}",
                flush=True,
            )

            started = time.perf_counter()

            try:
                emails = get_emails_for_conversation(
                    conversation_key
                )

                if not emails:
                    mark_analysis_skipped(conversation_key)
                    skipped += 1
                    print("Переписка не найдена в базе.")
                    continue

                thread_text = build_thread_text(emails)

                if not thread_text.strip():
                    mark_analysis_skipped(conversation_key)
                    skipped += 1
                    print("В переписке нет текста.")
                    continue

                conversation = {
                    "conversation_key": conversation_key,
                    "conversation_id": item["conversation_id"],
                    "subject": subject,
                }

                print(f"Сообщений в переписке: {len(emails)}")
                print(f"Размер текста: {len(thread_text):,} символов")
                print(f"Модель: {model_name}")

                # Если ждали ответа, а он пришёл, ожидание закончилось.
                reverted = revert_stale_waiting(conversation_key, emails)
                for task_id in reverted:
                    print(
                        f"Задача {task_id}: пришёл ответ, "
                        f"«ожидание ответа» -> «активная».",
                        flush=True,
                    )

                # ---- Шаг 1: новые задачи ----
                known_tasks = get_known_tasks_for_conversation(
                    conversation_key
                )

                print("Шаг 1/2: поиск новых задач...", flush=True)
                result, raw_tasks = analyze_thread_for_tasks(
                    provider,
                    client,
                    subject,
                    thread_text,
                    known_tasks,
                )

                tasks = result["tasks"]

                saved = save_conversation_tasks(
                    conversation=conversation,
                    emails=emails,
                    tasks=tasks,
                )

                # ---- Шаг 2: статусы открытых задач ----
                open_tasks = get_open_tasks_for_conversation(
                    conversation_key
                )

                decisions = []
                status_changes = 0

                if open_tasks:
                    print(
                        f"Шаг 2/2: проверка статусов "
                        f"({len(open_tasks)} откр. задач, режим "
                        f"{STATUS_MODE})...",
                        flush=True,
                    )
                    accepted, notes, decisions = determine_status_updates(
                        provider,
                        client,
                        subject,
                        thread_text,
                        open_tasks,
                        emails,
                    )

                    for decision in decisions:
                        if decision.get("new_status") == "no_change":
                            print(
                                f"Статус задачи {decision['task_id']}: "
                                f"без изменений "
                                f"({decision.get('reason', '')}).",
                                flush=True,
                            )

                    for task_id, note in notes:
                        print(
                            f"Статус задачи "
                            f"{task_id if task_id is not None else 'без ID'}: "
                            f"{note}.",
                            flush=True,
                        )

                    status_changes = apply_status_updates(
                        conversation_key,
                        accepted,
                    )

                    for change in accepted:
                        print(
                            f"Статус задачи {change['task_id']} "
                            f"«{change['title']}»: "
                            f"{STATUS_NAMES.get(change['old_status'], change['old_status'])}"
                            f" -> "
                            f"{STATUS_NAMES.get(change['status'], change['status'])}",
                            flush=True,
                        )
                else:
                    print("Открытых задач нет, проверка статусов не нужна.")

                combined_raw = json.dumps(
                    {"tasks": tasks, "status_updates": decisions},
                    ensure_ascii=False,
                )

                save_analysis_result(
                    conversation_key=conversation_key,
                    raw_response=combined_raw,
                    tasks_found=len(tasks),
                    model_name=model_name,
                )

                mark_analysis_completed(conversation_key)

                completed += 1
                total_tasks += saved
                total_status_changes += status_changes

                print(f"Задач обнаружено моделью: {len(tasks)}")
                print(f"Задач сохранено/обновлено: {saved}")
                print(f"Изменений статуса: {status_changes}")

                if not tasks:
                    print(
                        "Модель не обнаружила новых задач. "
                        "Исходный ответ сохранён."
                    )

                for task_number, task in enumerate(tasks, start=1):
                    print(
                        f"  {task_number}. "
                        f"{task.get('task_title', '')}"
                    )
                    print(
                        f"     Категория: "
                        f"{task.get('task_kind', 'explicit')}"
                    )
                    print(
                        f"     Происхождение: "
                        f"{task.get('task_origin', 'не определено')}"
                    )
                    print(
                        f"     Тип: {task.get('action_type', '')}"
                        f" | Приоритет: {task.get('priority', '')}"
                    )
                    print(
                        f"     Ответственный: "
                        f"{task.get('responsible') or 'Не определён'}"
                    )
                    print(
                        f"     Срок: "
                        f"{task.get('deadline') or 'Не указан'}"
                    )

            except Exception as error:
                failed += 1

                mark_analysis_error(
                    conversation_key,
                    f"{type(error).__name__}: {error}",
                )

                print(
                    f"Ошибка анализа: "
                    f"{type(error).__name__}: {error}",
                    flush=True,
                )

            print_duration(
                "анализ переписки",
                time.perf_counter() - started,
            )

    finally:
        if client:
            client.close()

    print("\n" + "-" * 75)
    print("ИТОГИ АНАЛИЗА")
    print("-" * 75)

    print(f"Успешно обработано переписок: {completed}")
    print(f"Ошибок: {failed}")
    print(f"Пропущено: {skipped}")
    print(f"Задач сохранено/обновлено: {total_tasks}")
    print(f"Изменений статуса: {total_status_changes}")

    print_duration(
        "весь анализ",
        time.perf_counter() - total_started,
    )
    return failed
