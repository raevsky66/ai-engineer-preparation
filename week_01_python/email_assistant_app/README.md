# Email Assistant

Launch the desktop interface from the `week_01_python` directory:

```powershell
.\.venv\Scripts\python.exe -m email_assistant_app.gui
```

You can also double-click `email_assistant_app\start_gui.bat`.

Choose Ollama or Gemini, then click **Запустить**. Output and errors appear in
the window and are saved in `email_assistant_app/email_debug/logs/`.

Install dependencies into the virtual environment with:

```powershell
.\.venv\Scripts\python.exe -m pip install -r email_assistant_app\requirements.txt
```

## Project layout

- `config.py` — connection, model, and database settings
- `prompts.py` — model instructions and response schemas
- `database.py` — SQLite schema, queue, and persistence
- `exchange.py` — Exchange connection and mail synchronization
- `analysis.py` — thread preparation and Ollama/Gemini analysis
- `reports.py` — task and conversation reports
- `app.py` — application flow and log setup
- `gui.py` and `viewer.py` — desktop controls, task filters, conversation search, and CSV export
- `data/email_assistant.db` — local mail and analysis database
- `email_debug/logs/` — console output and errors for each run

## Как определяется статус задачи

Анализ каждой переписки идёт в два шага:

1. **Новые задачи** - модель ищет, что Дмитрию ещё предстоит сделать.
   Статусы и `task_id` на этом шаге не возвращаются.
2. **Статусы открытых задач** - отдельный короткий запрос. `task_id` в схеме
   ответа ограничен реальными ID открытых задач переписки.

Статусы задачи:

- `new` - активная: действие ожидается от Дмитрия;
- `waiting` - ожидание ответа: Дмитрий свою часть сделал (ответил, запросил,
  переслал), последнее письмо по теме его, ответа ещё нет;
- `needs_review` - «Проверить»: завершение или отмена без явного
  подтверждения в цитате, нужна ручная проверка;
- `completed`, `cancelled` - закрытые.

`waiting` автоматически возвращается в `new`, как только в переписке
появляется входящее письмо позже письма-основания. Основание смены статуса
(дата и цитата) хранится в `status_evidence_date` и `status_evidence_quote`
и показывается в карточке задачи.

## Итерация 2: что добавлено

### Окно задач: множественный выбор
- Ctrl/Shift+клик выбирают несколько задач, Ctrl+A выбирает все показанные.
- Выбор строки-группы (при группировке) выбирает все задачи группы.
- Кнопки «Завершить», «Отменить», «Ждём ответ», «Вернуть в активные»
  применяются ко всем выбранным задачам, для которых действие подходит
  (остальные пропускаются), с одним подтверждением на всю пачку.

### Определение статуса (config.STATUS_MODE)
- `per_task` (по умолчанию): отдельный короткий запрос на каждую открытую
  задачу. Модель не может подставить `task_id` и не копирует один ответ на
  все задачи переписки. Начало запроса (тема и переписка) одинаково для всех
  задач переписки, поэтому Ollama переиспользует его из кэша.
- `batch`: один запрос на все открытые задачи (быстрее, менее точно).
- «Ожидание ответа» принимается только если последнее письмо переписки (не
  считая автоответов) написал Дмитрий. Основанием служит это письмо, поэтому
  неточная цитата модели его не отменяет.
- Автоответы (Planfix, noreply и т.п., список в config.AUTO_REPLY_*) не
  снимают ожидание ответа.
- Завершение без явного подтверждения в цитате получает статус «Проверить».

### Дубли
Новая задача не создаётся, если совпадает с известной: одинаковая
формулировка при любом типе действия, очень похожая (>= 0.8) при любом,
умеренно похожая (>= 0.6) при одинаковом типе (config.DUPLICATE_*).

### Инструменты (запуск из каталога, где лежит папка email_assistant_app)

Очистка дублей в уже накопленной базе:

    python -m email_assistant_app.dedupe_tasks               # отчёт
    python -m email_assistant_app.dedupe_tasks --cross-thread
    python -m email_assistant_app.dedupe_tasks --apply       # с резервной копией

Эталонная разметка и оценка качества:

    python -m email_assistant_app.label_export               # data/label_set.csv
    (заполнить колонку label, см. data/label_instructions.txt)
    python -m email_assistant_app.eval_status --baseline-only
    python -m email_assistant_app.eval_status --mode per_task --mode batch --repeat 2

Оценка не пишет в рабочую базу и не трогает Exchange. Отчёты лежат в
data/eval_reports/ (Markdown и JSON). Чтобы сравнить варианты инструкции,
положите их в текстовые файлы и добавьте `--status-prompt файл1.txt
--status-prompt файл2.txt`.

### Просьбы к другим людям (requested)
Если вы сами написали коллегам, подрядчикам или подчинённым с просьбой,
вопросом или запросом на согласование и ждёте результата, создаётся одна
задача-отслеживание (`task_origin = requested`, ответственный - вы).
- Если последнее письмо переписки (не считая автоответов) ваше, задача сразу
  получает статус «ждём ответ», основанием служит ваше письмо.
- Когда приходит ответ, статус возвращается в «активная», и модель решает:
  закрыть задачу (результат получен) или оставить активной (ответ требует
  ваших действий).
- Выключатель: `TRACK_REQUESTED_TASKS = False` в config.py.
