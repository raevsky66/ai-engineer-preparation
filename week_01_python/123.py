
from pathlib import Path

SOURCE_PATH = Path(
    r"C:\OneDrive\app\ai-engineer-preparation\week_01_python\email_assistant_v10_modular.py"
)

text = SOURCE_PATH.read_text(encoding="utf-8").splitlines()

keywords = [
    "task_status",
    "task_origin",
    "conversation_tasks",
    "INSERT INTO",
    "UPDATE conversation_tasks",
    "def save",
    "def upsert",
]

found = set()

for keyword in keywords:
    matches = [
        i for i, line in enumerate(text)
        if keyword.lower() in line.lower()
    ]

    if not matches:
        continue

    print("\n" + "=" * 90)
    print("ПОИСК:", keyword, "| Совпадений:", len(matches))

    for i in matches:
        # Не печатаем один и тот же участок несколько раз
        start = max(0, i - 8)
        end = min(len(text), i + 15)

        if any(n in found for n in range(start, end)):
            continue

        found.update(range(start, end))

        print(f"\n--- Строки {start + 1}-{end} ---")
        for n in range(start, end):
            print(f"{n + 1:5}: {text[n]}")

