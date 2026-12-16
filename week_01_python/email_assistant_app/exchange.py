import time
import urllib3
from datetime import timedelta

from exchangelib import Account, Configuration, Credentials, DELEGATE, NTLM
from exchangelib.protocol import BaseProtocol, NoVerifyHTTPAdapter

from .config import (
    EWS_URL,
    EXCHANGE_PASSWORD,
    FETCH_CHUNK_SIZE,
    INITIAL_LOOKBACK_DAYS,
    MAILBOX,
    OVERLAP_DAYS,
    USERNAME,
)
from .database import (
    get_sync_watermark,
    print_duration,
    save_email,
    update_sync_watermark,
    utc_now,
)

BaseProtocol.HTTP_ADAPTER_CLS = NoVerifyHTTPAdapter
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def connect_to_exchange():
    credentials = Credentials(
        username=USERNAME,
        password=EXCHANGE_PASSWORD,
    )

    config = Configuration(
        service_endpoint=EWS_URL,
        credentials=credentials,
        auth_type=NTLM,
    )

    return Account(
        primary_smtp_address=MAILBOX,
        config=config,
        autodiscover=False,
        access_type=DELEGATE,
    )


def get_inbox_folders(inbox):
    folders = [inbox]
    folders.extend(list(inbox.walk()))
    return folders


def fetch_messages(account, messages, folder, only_fields):
    ids = []

    for message in messages:
        if not message.id:
            raise ValueError(
                f"У письма отсутствует ID: {message.subject}"
            )

        ids.append((message.id, message.changekey))

    started = time.perf_counter()

    fetched = list(
        account.fetch(
            ids=ids,
            folder=folder,
            only_fields=only_fields,
            chunk_size=FETCH_CHUNK_SIZE,
        )
    )

    return fetched, time.perf_counter() - started


def sync_folder(account, folder, direction, date_field):
    folder_id = str(folder.id or "")
    folder_name = folder.name or "Без названия"

    if not folder_id:
        print(
            f"Ошибка: у папки {folder_name} отсутствует ID.",
            flush=True,
        )
        return {
            "selected": 0,
            "successful": 0,
            "failed": 1,
            "query_time": 0,
            "fetch_time": 0,
            "db_time": 0,
        }

    last_sync = get_sync_watermark(direction, folder_id)
    since = last_sync - timedelta(days=OVERLAP_DAYS)

    print(f"\nПапка: {folder_name}", flush=True)
    print(
        f"Последняя синхронизация: "
        f"{last_sync.astimezone().strftime('%d.%m.%Y %H:%M:%S')}",
        flush=True,
    )
    print(
        f"Ищем письма начиная с: "
        f"{since.astimezone().strftime('%d.%m.%Y %H:%M:%S')}",
        flush=True,
    )

    query_started = time.perf_counter()

    try:
        query = (
            folder.all()
            .filter(**{f"{date_field}__gte": since})
            .only(
                "id",
                "changekey",
                "conversation_id",
                "subject",
                "sender",
                date_field,
            )
            .order_by(f"-{date_field}")
        )

        selected = list(query)

    except Exception as error:
        query_time = time.perf_counter() - query_started

        print(
            f"Ошибка запроса заголовков: "
            f"{type(error).__name__}: {error}",
            flush=True,
        )

        return {
            "selected": 0,
            "successful": 0,
            "failed": 1,
            "query_time": query_time,
            "fetch_time": 0,
            "db_time": 0,
        }

    query_time = time.perf_counter() - query_started

    print(f"Найдено писем для проверки: {len(selected)}")
    print_duration("запрос заголовков", query_time)

    successful = 0
    failed = 0
    fetch_total = 0
    db_total = 0

    for start in range(0, len(selected), FETCH_CHUNK_SIZE):
        batch = selected[start:start + FETCH_CHUNK_SIZE]

        batch_number = start // FETCH_CHUNK_SIZE + 1
        batch_count = (
            len(selected) + FETCH_CHUNK_SIZE - 1
        ) // FETCH_CHUNK_SIZE

        print(
            f"\nПакет {batch_number}/{batch_count}: "
            f"{len(batch)} писем",
            flush=True,
        )

        try:
            fetched, fetch_time = fetch_messages(
                account,
                batch,
                folder,
                only_fields=[
                    "conversation_id",
                    "subject",
                    "sender",
                    "to_recipients",
                    date_field,
                    "body",
                ],
            )

            fetch_total += fetch_time

            print(f"Получено результатов: {len(fetched)}")
            print_duration("получение полных писем", fetch_time)

            if len(fetched) != len(batch):
                print(
                    "Ошибка: количество результатов не совпадает "
                    "с количеством запрошенных писем.",
                    flush=True,
                )
                failed += len(batch)
                continue

            for original, result in zip(batch, fetched):
                if isinstance(result, Exception):
                    failed += 1
                    print(
                        f"Ошибка получения письма "
                        f"{original.subject}: {result}",
                        flush=True,
                    )
                    continue

                try:
                    message_date = getattr(result, date_field)

                    db_time = save_email(
                        direction=direction,
                        message=result,
                        folder=folder,
                        folder_name=folder_name,
                        message_date=message_date,
                    )

                    db_total += db_time
                    successful += 1

                except Exception as error:
                    failed += 1
                    print(
                        f"Ошибка сохранения письма "
                        f"{original.subject}: "
                        f"{type(error).__name__}: {error}",
                        flush=True,
                    )

        except Exception as error:
            failed += len(batch)

            print(
                f"Ошибка пакетной загрузки: "
                f"{type(error).__name__}: {error}",
                flush=True,
            )

    if failed == 0:
        try:
            update_sync_watermark(
                direction=direction,
                folder_id=folder_id,
                folder_name=folder_name,
                timestamp=utc_now().timestamp(),
            )

            print("Контрольная точка обновлена.", flush=True)

        except Exception as error:
            failed += 1
            print(
                f"Ошибка обновления контрольной точки: "
                f"{type(error).__name__}: {error}",
                flush=True,
            )
    else:
        print(
            "Контрольная точка НЕ обновлена. "
            "При следующем запуске письма будут проверены повторно.",
            flush=True,
        )

    print("\nРезультат синхронизации папки:")
    print(f"  Найдено: {len(selected)}")
    print(f"  Успешно обработано: {successful}")
    print(f"  Ошибок: {failed}")
    print_duration("запрос заголовков", query_time)
    print_duration("загрузка полных писем", fetch_total)
    print_duration("запись в SQLite", db_total)

    return {
        "selected": len(selected),
        "successful": successful,
        "failed": failed,
        "query_time": query_time,
        "fetch_time": fetch_total,
        "db_time": db_total,
    }


def sync_incoming(account):
    total_started = time.perf_counter()

    print("\n" + "=" * 75)
    print("СИНХРОНИЗАЦИЯ ВХОДЯЩИХ ПИСЕМ")
    print("=" * 75)

    folders_started = time.perf_counter()

    try:
        folders = get_inbox_folders(account.inbox)

    except Exception as error:
        print(
            f"Ошибка получения списка папок: "
            f"{type(error).__name__}: {error}",
            flush=True,
        )
        return 1

    print(f"Найдено папок: {len(folders)}")
    print_duration(
        "получение списка папок",
        time.perf_counter() - folders_started,
    )

    totals = {
        "selected": 0,
        "successful": 0,
        "failed": 0,
        "query_time": 0,
        "fetch_time": 0,
        "db_time": 0,
    }

    for number, folder in enumerate(folders, start=1):
        print(f"\n[{number}/{len(folders)}]", flush=True)

        result = sync_folder(
            account=account,
            folder=folder,
            direction="incoming",
            date_field="datetime_received",
        )

        for key in totals:
            totals[key] += result[key]

    print("\n" + "-" * 75)
    print("ИТОГИ СИНХРОНИЗАЦИИ ВХОДЯЩИХ")
    print("-" * 75)

    print(f"Папок обработано: {len(folders)}")
    print(f"Найдено писем: {totals['selected']}")
    print(f"Успешно обработано: {totals['successful']}")
    print(f"Ошибок: {totals['failed']}")

    print_duration("запросы заголовков", totals["query_time"])
    print_duration("загрузка полных писем", totals["fetch_time"])
    print_duration("запись в SQLite", totals["db_time"])

    print_duration(
        "вся синхронизация входящих",
        time.perf_counter() - total_started,
    )
    return totals["failed"]


def sync_sent(account):
    total_started = time.perf_counter()

    print("\n" + "=" * 75)
    print("СИНХРОНИЗАЦИЯ ОТПРАВЛЕННЫХ ПИСЕМ")
    print("=" * 75)

    result = sync_folder(
        account=account,
        folder=account.sent,
        direction="sent",
        date_field="datetime_sent",
    )

    print("\nИТОГИ СИНХРОНИЗАЦИИ ОТПРАВЛЕННЫХ")
    print(f"Найдено писем: {result['selected']}")
    print(f"Успешно обработано: {result['successful']}")
    print(f"Ошибок: {result['failed']}")

    print_duration(
        "вся синхронизация отправленных",
        time.perf_counter() - total_started,
    )
    return result["failed"]
