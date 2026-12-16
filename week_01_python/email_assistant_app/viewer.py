"""Searchable task and conversation views for the desktop application."""

import csv
import sqlite3
from collections import Counter
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from .analysis import html_to_text
from .config import DB_PATH, TASK_ORIGIN_LABELS
from .database import (
    format_date,
    get_conversation_key,
    get_emails_for_conversation,
    set_task_status,
    set_tasks_status,
)


STATUS_LABELS = {
    "new": "Активная",
    "needs_review": "Проверить",
    "waiting": "Ждём ответ",
    "completed": "Завершена",
    "done": "Завершена",
    "cancelled": "Отменена",
}

KIND_LABELS = {
    "explicit": "Явное поручение",
    "implied": "Подразумеваемое действие",
    "awaiting_response": "Ожидается ответ",
}


class ResultsViewer:
    def __init__(self, parent):
        self.parent = parent
        self.task_rows = []
        self.visible_task_ids = []
        self.tasks_by_id = {}
        self.conversations_by_key = {}

        self.search = tk.StringVar()
        self.task_status = tk.StringVar(value="Активные")
        self.priority = tk.StringVar(value="Все")
        self.grouping = tk.StringVar(value="По перепискам")
        self.conversation_search = tk.StringVar()
        self.summary = tk.StringVar(value="Загрузка результатов…")

        self._build_ui()
        self.refresh()

    def _build_ui(self):
        notebook = ttk.Notebook(self.parent)
        notebook.pack(fill="both", expand=True)

        tasks_tab = ttk.Frame(notebook, padding=10)
        conversations_tab = ttk.Frame(notebook, padding=10)
        notebook.add(tasks_tab, text="Задачи")
        notebook.add(conversations_tab, text="Переписки")

        self._build_tasks_tab(tasks_tab)
        self._build_conversations_tab(conversations_tab)

    def _build_tasks_tab(self, parent):
        filters = ttk.Frame(parent)
        filters.pack(fill="x", pady=(0, 8))

        ttk.Label(filters, text="Поиск:").pack(side="left")
        search_entry = ttk.Entry(filters, textvariable=self.search, width=28)
        search_entry.pack(side="left", padx=(5, 12))
        search_entry.bind("<KeyRelease>", lambda _event: self.refresh_tasks())

        ttk.Label(filters, text="Статус:").pack(side="left")
        ttk.Combobox(
            filters,
            textvariable=self.task_status,
            values=("Активные", "Ожидают ответа", "Все", "Требуют проверки", "Завершённые", "Отменённые"),
            state="readonly",
            width=17,
        ).pack(side="left", padx=(5, 12))

        ttk.Label(filters, text="Приоритет:").pack(side="left")
        ttk.Combobox(
            filters,
            textvariable=self.priority,
            values=("Все", "critical", "high", "normal", "low"),
            state="readonly",
            width=11,
        ).pack(side="left", padx=(5, 12))

        ttk.Label(filters, text="Группировка:").pack(side="left")
        ttk.Combobox(
            filters,
            textvariable=self.grouping,
            values=("По перепискам", "По статусу", "Без группировки"),
            state="readonly",
            width=17,
        ).pack(side="left", padx=(5, 12))

        ttk.Button(filters, text="Обновить", command=self.refresh).pack(side="left")
        ttk.Button(filters, text="Экспорт CSV", command=self.export_tasks).pack(
            side="right"
        )

        for variable in (self.task_status, self.priority, self.grouping):
            variable.trace_add("write", lambda *_args: self.refresh_tasks())

        pane = ttk.Panedwindow(parent, orient="horizontal")
        pane.pack(fill="both", expand=True)

        list_frame = ttk.Frame(pane)
        detail_frame = ttk.Frame(pane, padding=(10, 0, 0, 0))
        pane.add(list_frame, weight=3)
        pane.add(detail_frame, weight=2)

        self.task_tree = ttk.Treeview(
            list_frame,
            columns=("status", "priority", "deadline"),
            show="tree headings",
            selectmode="extended",
        )
        self.task_tree.heading("#0", text="Задача / переписка")
        self.task_tree.heading("status", text="Статус")
        self.task_tree.heading("priority", text="Приоритет")
        self.task_tree.heading("deadline", text="Срок")
        self.task_tree.column("#0", width=360, minwidth=180)
        self.task_tree.column("status", width=90, anchor="center")
        self.task_tree.column("priority", width=80, anchor="center")
        self.task_tree.column("deadline", width=120, anchor="center")
        task_scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.task_tree.yview
        )
        task_xscroll = ttk.Scrollbar(
            list_frame, orient="horizontal", command=self.task_tree.xview
        )
        self.task_tree.configure(
            yscrollcommand=task_scroll.set,
            xscrollcommand=task_xscroll.set,
        )
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)
        self.task_tree.grid(row=0, column=0, sticky="nsew")
        task_scroll.grid(row=0, column=1, sticky="ns")
        task_xscroll.grid(row=1, column=0, sticky="ew")
        self.task_tree.bind("<<TreeviewSelect>>", self._show_task_details)
        self.task_tree.bind("<Control-a>", self._select_all_tasks)
        self.task_tree.bind("<Control-A>", self._select_all_tasks)
        self.task_tree.bind("<Double-1>", lambda _event: self.open_selected_thread())

        ttk.Label(detail_frame, text="Карточка задачи", font=("Segoe UI", 12, "bold")).pack(
            anchor="w", pady=(0, 6)
        )
        self.task_details = ScrolledText(
            detail_frame, wrap="word", height=20, state="disabled"
        )
        self.task_details.pack(fill="both", expand=True)
        ttk.Button(
            detail_frame,
            text="Открыть письма переписки",
            command=self.open_selected_thread,
        ).pack(anchor="w", pady=(8, 0))
        task_actions = ttk.Frame(detail_frame)
        task_actions.pack(anchor="w", pady=(8, 0))
        self.complete_task_button = ttk.Button(
            task_actions,
            text="Завершить задачу",
            command=lambda: self._change_selected_task_status("completed"),
            state="disabled",
        )
        self.complete_task_button.pack(side="left")
        self.cancel_task_button = ttk.Button(
            task_actions,
            text="Отменить задачу",
            command=lambda: self._change_selected_task_status("cancelled"),
            state="disabled",
        )
        self.cancel_task_button.pack(side="left", padx=(8, 0))
        self.waiting_task_button = ttk.Button(
            task_actions,
            text="Ждём ответ",
            command=lambda: self._change_selected_task_status("waiting"),
            state="disabled",
        )
        self.waiting_task_button.pack(side="left", padx=(8, 0))
        self.reopen_task_button = ttk.Button(
            task_actions,
            text="Вернуть в активные",
            command=lambda: self._change_selected_task_status("new"),
            state="disabled",
        )
        self.reopen_task_button.pack(side="left", padx=(8, 0))

        ttk.Label(parent, textvariable=self.summary).pack(anchor="w", pady=(8, 0))

    def _build_conversations_tab(self, parent):
        filters = ttk.Frame(parent)
        filters.pack(fill="x", pady=(0, 8))
        ttk.Label(filters, text="Поиск по теме/отправителю:").pack(side="left")
        entry = ttk.Entry(filters, textvariable=self.conversation_search, width=38)
        entry.pack(side="left", padx=6)
        entry.bind("<KeyRelease>", lambda _event: self.refresh_conversations())
        ttk.Button(filters, text="Обновить", command=self.refresh).pack(side="left")

        columns = ("subject", "date", "direction", "messages", "analysis", "tasks")
        list_frame = ttk.Frame(parent)
        list_frame.pack(fill="both", expand=True)
        self.conversation_tree = ttk.Treeview(
            list_frame, columns=columns, show="headings", selectmode="browse"
        )
        headings = {
            "subject": ("Тема переписки", 380),
            "date": ("Последнее письмо", 145),
            "direction": ("Последнее", 155),
            "messages": ("Писем", 70),
            "analysis": ("Анализ", 105),
            "tasks": ("Задач", 70),
        }
        for column, (title, width) in headings.items():
            self.conversation_tree.heading(column, text=title)
            self.conversation_tree.column(column, width=width, anchor="center")
        self.conversation_tree.column("subject", anchor="w", width=380, minwidth=220)
        self.conversation_tree.column("direction", anchor="w", width=170)
        scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.conversation_tree.yview
        )
        xscroll = ttk.Scrollbar(
            list_frame, orient="horizontal", command=self.conversation_tree.xview
        )
        self.conversation_tree.configure(
            yscrollcommand=scroll.set,
            xscrollcommand=xscroll.set,
        )
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)
        self.conversation_tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        self.conversation_tree.bind("<<TreeviewSelect>>", self._show_conversation_details)
        self.conversation_tree.bind("<Double-1>", lambda _event: self.open_selected_conversation())

        self.conversation_details = tk.StringVar(value="Выбери переписку для просмотра деталей.")
        footer = ttk.Frame(parent)
        footer.pack(fill="x", pady=(8, 0))
        ttk.Label(footer, textvariable=self.conversation_details).pack(side="left", fill="x", expand=True)
        ttk.Button(
            footer,
            text="Открыть письма",
            command=self.open_selected_conversation,
        ).pack(side="right")

    def refresh(self):
        if not DB_PATH.exists():
            self.summary.set("База ещё не создана. Запусти синхронизацию почты.")
            return
        try:
            connection = sqlite3.connect(DB_PATH, timeout=5)
            connection.row_factory = sqlite3.Row
            self.task_rows = connection.execute("""
                SELECT ct.*, ca.analysis_status AS conversation_analysis_status
                FROM conversation_tasks AS ct
                LEFT JOIN conversation_analysis AS ca
                  ON ca.conversation_key = ct.conversation_key
                ORDER BY
                    CASE ct.priority
                        WHEN 'critical' THEN 1
                        WHEN 'high' THEN 2
                        WHEN 'normal' THEN 3
                        ELSE 4
                    END,
                    CASE WHEN ct.deadline IS NULL THEN 1 ELSE 0 END,
                    ct.deadline,
                    ct.updated_at DESC
            """).fetchall()
            self.conversations_by_key = self._load_conversations(connection)
            connection.close()
        except sqlite3.Error as error:
            self.summary.set(f"Не удалось прочитать базу: {error}")
            return

        self.tasks_by_id = {row["id"]: row for row in self.task_rows}
        self.refresh_tasks()
        self.refresh_conversations()

    def refresh_tasks(self):
        if not hasattr(self, "task_tree"):
            return
        self.task_tree.delete(*self.task_tree.get_children())
        self.visible_task_ids = []

        search_text = self.search.get().strip().casefold()
        selected_status = self.task_status.get()
        selected_priority = self.priority.get()
        grouping = self.grouping.get()

        rows = []
        for task in self.task_rows:
            status = task["status"]
            if selected_status == "Активные" and status not in ("new", "needs_review"):
                continue
            if selected_status == "Ожидают ответа" and status != "waiting":
                continue
            if selected_status == "Требуют проверки" and status != "needs_review":
                continue
            if selected_status == "Завершённые" and status not in ("completed", "done"):
                continue
            if selected_status == "Отменённые" and status != "cancelled":
                continue
            if selected_priority != "Все" and task["priority"] != selected_priority:
                continue
            haystack = " ".join(str(task[key] or "") for key in (
                "subject", "task_title", "summary", "action_type", "responsible"
            )).casefold()
            if search_text and search_text not in haystack:
                continue
            rows.append(task)

        groups = {}
        used_group_labels = set()
        for task in rows:
            if grouping == "По перепискам":
                group_name = task["subject"] or "Без темы"
                group_key = task["conversation_key"]
            elif grouping == "По статусу":
                group_name = STATUS_LABELS.get(task["status"], task["status"])
                group_key = task["status"]
            else:
                group_name = None
                group_key = None

            parent_id = ""
            if group_name is not None:
                if group_key not in groups:
                    parent_id = f"group:{len(groups)}"
                    label = group_name
                    if label in used_group_labels and grouping == "По перепискам":
                        label = f"{label} [{group_key[-8:]}]"
                    used_group_labels.add(group_name)
                    groups[group_key] = parent_id
                    self.task_tree.insert(
                        "", "end", iid=parent_id, text=label,
                        values=("", "", ""), open=True, tags=("group",),
                    )
                parent_id = groups[group_key]

            task_id = task["id"]
            self.visible_task_ids.append(task_id)
            deadline = format_date(task["deadline"]) if task["deadline"] else "—"
            self.task_tree.insert(
                parent_id,
                "end",
                iid=f"task:{task_id}",
                text=task["task_title"],
                values=(
                    STATUS_LABELS.get(task["status"], task["status"]),
                    task["priority"],
                    deadline,
                ),
            )

        total = len(self.task_rows)
        self.summary.set(
            f"Показано задач: {len(rows)} из {total}. "
            f"Ctrl/Shift - выбор нескольких задач, Ctrl+A - все показанные, "
            f"выбор группы выбирает все её задачи. "
            f"Двойной щелчок открывает письма переписки."
        )
        self._set_text(self.task_details, "Выбери задачу слева для просмотра подробностей.")

    def _selected_task_ids(self):
        """ID выбранных задач. Выбранная группа даёт все задачи группы."""
        ids = []
        for item_id in self.task_tree.selection():
            if item_id.startswith("task:"):
                ids.append(int(item_id.split(":", 1)[1]))
            elif item_id.startswith("group:"):
                for child in self.task_tree.get_children(item_id):
                    if child.startswith("task:"):
                        ids.append(int(child.split(":", 1)[1]))
        seen = set()
        return [i for i in ids if not (i in seen or seen.add(i))]

    def _select_all_tasks(self, _event=None):
        items = []
        for item_id in self.task_tree.get_children(""):
            if item_id.startswith("task:"):
                items.append(item_id)
            else:
                items.extend(
                    child for child in self.task_tree.get_children(item_id)
                    if child.startswith("task:")
                )
        if items:
            self.task_tree.selection_set(items)
        return "break"

    def _show_task_details(self, _event=None):
        ids = self._selected_task_ids()
        tasks = [self.tasks_by_id[i] for i in ids if i in self.tasks_by_id]
        if not tasks:
            self._set_task_action_states(None)
            return

        self._set_task_action_states({task["status"] for task in tasks})

        if len(tasks) > 1:
            counts = Counter(task["status"] for task in tasks)
            lines = [f"Выбрано задач: {len(tasks)}", "", "По статусам:"]
            for status, number in counts.most_common():
                lines.append(
                    f"  {STATUS_LABELS.get(status, status)}: {number}"
                )
            lines += ["", "Задачи:"]
            for task in tasks[:15]:
                lines.append(f"  • {task['task_title']}")
            if len(tasks) > 15:
                lines.append(f"  …и ещё {len(tasks) - 15}")
            lines += [
                "",
                "Кнопки справа внизу применятся ко всем выбранным "
                "задачам, для которых это действие подходит.",
            ]
            self._set_text(self.task_details, "\n".join(lines))
            return

        task = tasks[0]

        origin = TASK_ORIGIN_LABELS.get(task["task_origin"], task["task_origin"])
        details = (
            f"Задача\n{task['task_title']}\n\n"
            f"Переписка\n{task['subject'] or 'Без темы'}\n\n"
            f"Суть\n{task['summary'] or 'Не указана'}\n\n"
            f"Статус: {STATUS_LABELS.get(task['status'], task['status'])}\n"
            f"Приоритет: {task['priority']}\n"
            f"Категория: {KIND_LABELS.get(task['task_kind'], task['task_kind'])}\n"
            f"Происхождение: {origin}\n"
            f"Действие: {task['action_type']}\n"
            f"Ответственный: {task['responsible'] or 'Не указан'}\n"
            f"Срок: {format_date(task['deadline'])}\n"
            f"Дата источника: {format_date(task['source_message_date'])}\n"
            f"{self._status_evidence_text(task)}"
            f"Последний анализ переписки: "
            f"{task['conversation_analysis_status'] or 'не найден'}"
        )
        self._set_text(self.task_details, details)

    @staticmethod
    def _status_evidence_text(task):
        quote = task["status_evidence_quote"]
        if not quote:
            return ""
        return (
            f"Основание статуса ({format_date(task['status_evidence_date'])}): "
            f"«{quote}»\n"
        )

    def _set_task_action_states(self, statuses):
        if statuses is None:
            statuses = set()
        elif isinstance(statuses, str):
            statuses = {statuses}
        else:
            statuses = set(statuses)

        open_any = bool(statuses & {"new", "needs_review", "waiting"})
        closed_any = bool(statuses & {"completed", "cancelled", "done"})
        can_wait = bool(statuses & {"new", "needs_review"})
        can_reopen = closed_any or "waiting" in statuses

        def state(flag):
            return "normal" if flag else "disabled"

        self.complete_task_button.configure(state=state(open_any))
        self.waiting_task_button.configure(state=state(can_wait))
        self.cancel_task_button.configure(state=state(open_any))
        self.reopen_task_button.configure(state=state(can_reopen))

    # Из каких статусов допустим переход в целевой статус.
    _ALLOWED_FROM = {
        "completed": {"new", "needs_review", "waiting"},
        "cancelled": {"new", "needs_review", "waiting"},
        "waiting": {"new", "needs_review"},
        "new": {"completed", "cancelled", "done", "waiting"},
    }

    def _change_selected_task_status(self, status):
        ids = self._selected_task_ids()
        tasks = []
        for task_id in ids:
            task = self.tasks_by_id.get(task_id)
            if task is not None and task["status"] in self._ALLOWED_FROM[status]:
                tasks.append(task)
        if not tasks:
            return

        skipped = len(ids) - len(tasks)

        labels = {
            "completed": "завершить",
            "cancelled": "отменить",
            "new": "вернуть в активные",
            "waiting": "перевести в «ожидание ответа»",
        }

        if len(tasks) == 1:
            question = (
                f"Вы уверены, что хотите {labels[status]} задачу?\n\n"
                f"{tasks[0]['task_title']}"
            )
        else:
            preview = "\n".join(f"• {task['task_title']}" for task in tasks[:10])
            if len(tasks) > 10:
                preview += f"\n…и ещё {len(tasks) - 10}"
            question = (
                f"Вы уверены, что хотите {labels[status]} задач: "
                f"{len(tasks)}?\n\n{preview}"
            )
            if skipped:
                question += (
                    f"\n\nПропущено (для их статуса действие не "
                    f"подходит): {skipped}"
                )

        if not messagebox.askyesno(
            "Изменить статус задач", question, parent=self.parent
        ):
            return

        task_ids = [task["id"] for task in tasks]
        try:
            changed = set_tasks_status(task_ids, status)
        except sqlite3.Error as error:
            messagebox.showerror(
                "Не удалось обновить задачи", str(error), parent=self.parent
            )
            return

        if changed != len(task_ids):
            messagebox.showwarning(
                "Часть задач не найдена",
                f"Обновлено {changed} из {len(task_ids)}. "
                f"Список будет обновлён.",
                parent=self.parent,
            )

        self.refresh()
        still_visible = [
            f"task:{task_id}" for task_id in task_ids
            if self.task_tree.exists(f"task:{task_id}")
        ]
        if still_visible:
            self.task_tree.selection_set(still_visible)
            self.task_tree.focus(still_visible[0])
            self.task_tree.see(still_visible[0])
            self._show_task_details()

    def _load_conversations(self, connection):
        emails = connection.execute("""
            SELECT * FROM emails ORDER BY message_date DESC
        """).fetchall()
        analysis = {
            row["conversation_key"]: row["analysis_status"]
            for row in connection.execute(
                "SELECT conversation_key, analysis_status FROM conversation_analysis"
            )
        }
        task_counts = {
            row["conversation_key"]: row["count"]
            for row in connection.execute("""
                SELECT conversation_key, COUNT(*) AS count
                FROM conversation_tasks GROUP BY conversation_key
            """)
        }

        grouped = {}
        for email in emails:
            key = get_conversation_key(email["conversation_id"], email["subject"])
            if not key:
                continue
            group = grouped.setdefault(key, {"emails": {}, "subject": email["subject"]})
            identity = (email["direction"], email["item_id"])
            old = group["emails"].get(identity)
            if old is None or (email["message_date"] or 0) > (old["message_date"] or 0):
                group["emails"][identity] = email

        result = {}
        for key, group in grouped.items():
            thread = list(group["emails"].values())
            latest = max(thread, key=lambda email: email["message_date"] or 0)
            incoming = sum(email["direction"] == "incoming" for email in thread)
            sent = sum(email["direction"] == "sent" for email in thread)
            result[key] = {
                "key": key,
                "subject": latest["subject"] or "Без темы",
                "latest": latest,
                "emails": thread,
                "incoming": incoming,
                "sent": sent,
                "status": "Входящее последнее" if latest["direction"] == "incoming" else "Отправлен ответ",
                "analysis": analysis.get(key, "в очереди не найдено"),
                "tasks": task_counts.get(key, 0),
            }
        return result

    def refresh_conversations(self):
        if not hasattr(self, "conversation_tree"):
            return
        self.conversation_tree.delete(*self.conversation_tree.get_children())
        search_text = self.conversation_search.get().strip().casefold()
        conversations = sorted(
            self.conversations_by_key.values(),
            key=lambda item: item["latest"]["message_date"] or 0,
            reverse=True,
        )
        visible_conversations = {}
        for index, item in enumerate(conversations):
            haystack = f"{item['subject']} {item['latest']['sender'] or ''}".casefold()
            if search_text and search_text not in haystack:
                continue
            self.conversation_tree.insert(
                "", "end", iid=f"conversation:{index}",
                values=(
                    item["subject"],
                    format_date(item["latest"]["message_date"]),
                    item["status"],
                    f"{item['incoming']} / {item['sent']}",
                    item["analysis"],
                    item["tasks"],
                ),
                text=item["subject"],
            )
            tree_id = f"conversation:{index}"
            visible_conversations[tree_id] = item
        self.conversation_by_tree_id = visible_conversations

    def _selected_conversation(self):
        selection = self.conversation_tree.selection()
        if not selection:
            return None
        return self.conversation_by_tree_id.get(selection[0])

    def _show_conversation_details(self, _event=None):
        item = self._selected_conversation()
        if item is None:
            return
        latest = item["latest"]
        self.conversation_details.set(
            f"{item['subject']} | От: {latest['sender'] or 'неизвестен'} | "
            f"Входящих: {item['incoming']} | Отправленных: {item['sent']} | "
            f"Анализ: {item['analysis']} | Задач: {item['tasks']}"
        )

    def open_selected_thread(self):
        ids = self._selected_task_ids()
        if not ids:
            return
        task = self.tasks_by_id.get(ids[0])
        if task:
            self._open_thread(task["conversation_key"], task["subject"])

    def open_selected_conversation(self):
        item = self._selected_conversation()
        if item:
            self._open_thread(item["key"], item["subject"])

    def _open_thread(self, conversation_key, subject):
        try:
            emails = get_emails_for_conversation(conversation_key)
        except sqlite3.Error as error:
            messagebox.showerror("Ошибка чтения переписки", str(error))
            return

        window = tk.Toplevel(self.parent)
        window.title(subject or "Переписка")
        window.geometry("850x620")
        body = ScrolledText(window, wrap="word", font=("Segoe UI", 10))
        body.pack(fill="both", expand=True, padx=10, pady=10)
        for email in emails:
            direction = "Отправлено Дмитрием" if email["direction"] == "sent" else "Получено"
            body.insert(
                "end",
                f"Дата: {format_date(email['message_date'])}\n"
                f"Направление: {direction}\n"
                f"От: {email['sender'] or 'неизвестен'}\n"
                f"Кому: {email['recipients'] or 'не указаны'}\n"
                f"Тема: {email['subject'] or 'без темы'}\n\n"
                f"{html_to_text(email['body']) or '[Пустое письмо]'}\n"
                f"{'─' * 72}\n\n",
            )
        body.configure(state="disabled")

    def export_tasks(self):
        if not self.visible_task_ids:
            messagebox.showinfo("Экспорт задач", "Нет задач для экспорта.")
            return
        path = filedialog.asksaveasfilename(
            title="Сохранить задачи",
            defaultextension=".csv",
            filetypes=(("CSV", "*.csv"),),
            initialfile="email_assistant_tasks.csv",
        )
        if not path:
            return
        fields = (
            "id", "task_title", "subject", "status", "priority", "task_kind",
            "task_origin", "action_type", "responsible", "deadline",
            "source_message_date", "summary",
        )
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.DictWriter(file, fieldnames=fields)
                writer.writeheader()
                for task_id in self.visible_task_ids:
                    task = self.tasks_by_id[task_id]
                    writer.writerow({field: task[field] for field in fields})
        except OSError as error:
            messagebox.showerror("Ошибка экспорта", str(error))
            return
        messagebox.showinfo("Экспорт задач", f"Сохранено задач: {len(self.visible_task_ids)}")

    @staticmethod
    def _set_text(widget, value):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")
