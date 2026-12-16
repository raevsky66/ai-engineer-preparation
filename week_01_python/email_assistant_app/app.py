import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from .database import initialize_database, seed_analysis_queue_from_existing_emails, requeue_old_analysis_versions, print_analysis_statistics, print_duration, get_pending_conversations
from .exchange import connect_to_exchange, sync_incoming, sync_sent
from .analysis import select_provider, analyze_pending_conversations
from .reports import print_database_statistics, print_task_statistics, print_task_report, print_report

def main(provider=None):
    total_started = time.perf_counter()

    if provider is None:
        provider = select_provider()

    print("\nИнициализация базы данных...", flush=True)
    initialize_database()

    print("\nПодключаемся к Exchange...", flush=True)

    connect_started = time.perf_counter()
    account = connect_to_exchange()
    connect_time = time.perf_counter() - connect_started

    print("Подключение успешно!", flush=True)
    print_duration("подключение к Exchange", connect_time)

    sync_errors = sync_incoming(account) + sync_sent(account)

    print_database_statistics()

    seed_analysis_queue_from_existing_emails()
    requeue_old_analysis_versions()

    print_analysis_statistics()

    analysis_errors = analyze_pending_conversations(provider)

    print_analysis_statistics()
    print_task_statistics()
    print_task_report()
    print_report()

    pending = get_pending_conversations()

    print(
        f"\nПереписок ожидают анализа: {len(pending)}",
        flush=True,
    )

    print("\n" + "=" * 75)
    print("ИТОГОВОЕ ВРЕМЯ РАБОТЫ")
    print("=" * 75)

    print_duration(
        "полное выполнение программы",
        time.perf_counter() - total_started,
    )
    return 1 if sync_errors or analysis_errors else 0


class TeeStream:
    """Write program output to both the console and a UTF-8 log file."""

    def __init__(self, console, log_file):
        self.console = console
        self.log_file = log_file

    def write(self, value):
        self.console.write(value)
        self.log_file.write(value)
        return len(value)

    def flush(self):
        self.console.flush()
        self.log_file.flush()

    def isatty(self):
        return self.console.isatty()


def configure_logging():
    log_directory = Path(__file__).with_name("email_debug") / "logs"
    log_directory.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    log_path = log_directory / f"email_assistant_{timestamp}.log"
    log_file = log_path.open("a", encoding="utf-8", buffering=1)

    sys.stdout = TeeStream(sys.__stdout__, log_file)
    sys.stderr = TeeStream(sys.__stderr__, log_file)
    print(f"Лог текущего запуска: {log_path}", flush=True)
    return log_file


def run(provider=None):
    log_file = configure_logging()
    try:
        return main(provider=provider)
    except KeyboardInterrupt:
        print("\nОперация остановлена пользователем.")
        return 130
    except Exception as error:
        print("\nКРИТИЧЕСКАЯ ОШИБКА:")
        print(type(error).__name__)
        print(error)
        traceback.print_exc()
        return 1
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        sys.stdout = sys.__stdout__
        sys.stderr = sys.__stderr__
        log_file.close()
