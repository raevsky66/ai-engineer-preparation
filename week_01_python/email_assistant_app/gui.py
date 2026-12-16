"""Small desktop interface for running the email assistant."""

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from .viewer import ResultsViewer

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
LOG_DIR = PACKAGE_DIR / "email_debug" / "logs"
VENV_PYTHON = PROJECT_DIR / ".venv" / "Scripts" / "python.exe"


class EmailAssistantGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Email Assistant")
        self.root.geometry("1280x820")
        self.root.minsize(1050, 650)

        self.output_queue = queue.Queue()
        self.process = None
        self.provider = tk.StringVar(value="ollama")
        self.status = tk.StringVar(value="Готов к запуску")

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._read_queue)

    def _build_ui(self):
        tabs = ttk.Notebook(self.root)
        tabs.pack(fill="both", expand=True)

        results_tab = ttk.Frame(tabs)
        run_tab = ttk.Frame(tabs)
        tabs.add(results_tab, text="Результаты")
        tabs.add(run_tab, text="Синхронизация и анализ")
        self.results_view = ResultsViewer(results_tab)

        toolbar = ttk.Frame(run_tab, padding=(12, 12, 12, 6))
        toolbar.pack(fill="x")

        ttk.Label(toolbar, text="Модель:").pack(side="left")
        self.provider_box = ttk.Combobox(
            toolbar,
            textvariable=self.provider,
            values=("ollama", "gemini"),
            state="readonly",
            width=12,
        )
        self.provider_box.pack(side="left", padx=(8, 14))

        self.start_button = ttk.Button(
            toolbar,
            text="Запустить",
            command=self._start,
        )
        self.start_button.pack(side="left")

        self.stop_button = ttk.Button(
            toolbar,
            text="Остановить",
            command=self._stop,
            state="disabled",
        )
        self.stop_button.pack(side="left", padx=8)

        ttk.Button(
            toolbar,
            text="Открыть папку логов",
            command=self._open_logs,
        ).pack(side="right")

        status_bar = ttk.Frame(run_tab, padding=(12, 0, 12, 8))
        status_bar.pack(fill="x")
        ttk.Label(status_bar, text="Состояние:").pack(side="left")
        ttk.Label(status_bar, textvariable=self.status).pack(
            side="left", padx=(6, 0)
        )

        self.output = ScrolledText(
            run_tab,
            wrap="word",
            font=("Consolas", 10),
            state="disabled",
        )
        self.output.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    def _append_output(self, text):
        self.output.configure(state="normal")
        self.output.insert("end", text)
        self.output.see("end")
        self.output.configure(state="disabled")

    def _start(self):
        if self.process and self.process.poll() is None:
            return

        python = VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable)
        environment = os.environ.copy()
        environment["PYTHONIOENCODING"] = "utf-8"

        command = [
            str(python),
            "-u",
            "-m",
            "email_assistant_app",
            "--provider",
            self.provider.get(),
        ]

        try:
            self.process = subprocess.Popen(
                command,
                cwd=PROJECT_DIR,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=environment,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as error:
            messagebox.showerror("Не удалось запустить", str(error))
            return

        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.configure(state="disabled")
        self.status.set("Выполняется")
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.provider_box.configure(state="disabled")

        threading.Thread(
            target=self._collect_output,
            args=(self.process,),
            daemon=True,
        ).start()

    def _collect_output(self, process):
        try:
            for line in process.stdout:
                self.output_queue.put(("output", line))
        finally:
            process.wait()
            self.output_queue.put(("exit", process.returncode))

    def _read_queue(self):
        try:
            while True:
                kind, value = self.output_queue.get_nowait()
                if kind == "output":
                    self._append_output(value)
                else:
                    self.status.set(
                        "Завершено без ошибок"
                        if value == 0
                        else f"Завершено с ошибками (код {value})"
                    )
                    self.start_button.configure(state="normal")
                    self.stop_button.configure(state="disabled")
                    self.provider_box.configure(state="readonly")
                    self.results_view.refresh()
        except queue.Empty:
            pass
        self.root.after(100, self._read_queue)

    def _stop(self):
        if self.process and self.process.poll() is None:
            self.status.set("Останавливается…")
            self.process.terminate()

    def _open_logs(self):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(LOG_DIR)

    def _on_close(self):
        if self.process and self.process.poll() is None:
            if not messagebox.askyesno(
                "Завершить работу?",
                "Программа ещё выполняется. Остановить её и закрыть окно?",
            ):
                return
            self.process.terminate()
        self.root.destroy()


def main():
    root = tk.Tk()
    EmailAssistantGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
