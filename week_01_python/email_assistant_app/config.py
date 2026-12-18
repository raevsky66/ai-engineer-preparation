from pathlib import Path

# ============================================================
# НАСТРОЙКИ
# ============================================================

EWS_URL = "https://xi.office.best-trade.ru/EWS/Exchange.asmx"
MAILBOX = "d.raevskiy@best-holding.com"
USERNAME = "d.raevskiy"

INITIAL_LOOKBACK_DAYS = 30
OVERLAP_DAYS = 2
FETCH_CHUNK_SIZE = 25
REPORT_LIMIT = 30

# Провайдеры AI
GEMINI_MODEL = "gemini-3.8-flash"

OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODEL = "qwen3:8b"
OLLAMA_CONTEXT = 8192
OLLAMA_TEMPERATURE = 0.1
OLLAMA_TIMEOUT = 1200
OLLAMA_RETRIES = 3
OLLAMA_RETRY_DELAY = 5

DEFAULT_PROVIDER = "ollama"

# Версия логики анализа.
ANALYSIS_PROMPT_VERSION = 20

MAX_ANALYSES_PER_RUN = 10

MAX_MESSAGES_PER_CONVERSATION = 40
MAX_CHARS_PER_MESSAGE = 8000
# Бюджет текста переписки подбирается под окно контекста. По логам запусков
# запрос занимает примерно 2700 токенов служебного текста и около 0.37 токена
# на символ переписки; ещё около 1200 токенов оставляем под ответ модели.
# Для окна 8192 это ~11 600 символов, для 16384 - 18 000 (верхняя граница).
MAX_TOTAL_THREAD_CHARS = min(18000, int((OLLAMA_CONTEXT - 3900) / 0.37))

DB_PATH = Path(__file__).with_name("data") / "email_assistant.db"


EXCHANGE_PASSWORD = 'Dimen060582'

TASK_ORIGINS = {"assigned", "promised", "self_assumed", "requested"}
TASK_ORIGIN_LABELS = {
    "assigned": "Изначально поручена Дмитрию",
    "promised": "Дмитрий самостоятельно пообещал",
    "self_assumed": "Дмитрий принял чужую задачу на себя",
    "requested": "Дмитрий запросил у других (ждём ответ)",
}

# Статусы задачи, при которых она считается открытой (не завершена и не отменена).
#   new          - активная: действие ожидается от Дмитрия
#   needs_review - требует ручной проверки (спорное закрытие или сбой)
#   waiting      - ожидание ответа: Дмитрий свою часть сделал, ждём других
OPEN_TASK_STATUSES = ("new", "needs_review", "waiting")

# Как определять статус открытых задач:
#   per_task - отдельный короткий запрос на каждую задачу (точнее: модель не
#              может скопировать один ответ на все задачи переписки);
#   batch    - один запрос на все открытые задачи переписки (быстрее).
STATUS_MODE = "per_task"

# Автоответы и служебные письма не считаются ответом по существу: они не
# снимают «ожидание ответа». Проверяется отправитель (подстрока, без учёта
# регистра) и начало текста письма.
AUTO_REPLY_SENDER_MARKERS = (
    "support@soho-service.ru",
    "noreply",
    "no-reply",
    "donotreply",
    "do-not-reply",
    "mailer-daemon",
    "postmaster",
)
AUTO_REPLY_BODY_MARKERS = (
    "по вашему письму создана задача",
    "автоматическое сообщение",
    "это автоматическое",
    "не отвечайте на это письмо",
    "автоответ",
    "out of office",
)

# Порог похожести формулировок задач при поиске дублей (0..1).
DUPLICATE_SIMILARITY_SAME_ACTION = 0.6   # при одинаковом типе действия
DUPLICATE_SIMILARITY_ANY_ACTION = 0.8    # при любом типе действия

# Отслеживать ли просьбы Дмитрия к другим людям (task_origin = requested)
# как задачи со статусом «ожидание ответа». False - такие задачи не
# сохраняются (если их оказалось слишком много).
TRACK_REQUESTED_TASKS = True

# Короткое входящее письмо (не длиннее этого числа символов без подписи и
# цитат), состоящее только из слов вроде «ок», «хорошо, спасибо», «принято»,
# считается подтверждением получения и не снимает «ожидание ответа»: по
# существу вам ещё не ответили.
SHORT_REPLY_CHARS = 40

# Правила по структуре переписки поверх ответа модели (см. analysis.
# apply_structural_rules):
#   * последнее письмо по существу отправил Дмитрий и в нём отказ или
#     перенаправление («обратитесь к ...») -> «отменена»;
#   * последнее письмо по существу отправил Дмитрий, ответа ещё нет, а модель
#     статус не меняла -> «ждём ответ» (кроме работы, которую Дмитрий сам взял
#     на себя: promised/self_assumed + «выполнить»).
# False - отключить и полагаться только на ответ модели.
STRUCTURAL_STATUS_RULES = True
