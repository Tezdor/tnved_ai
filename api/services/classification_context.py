import json
from functools import lru_cache
from pathlib import Path

from .analysis.catalog import classification_date


BASE = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def rules():
    return (BASE / "prompts/classification_rules.txt").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def notes():
    return json.loads((BASE.parent / "data/tnved_notes.json").read_text(encoding="utf-8"))


def classification_context(day, choices):
    data = notes()
    chapters = list(dict.fromkeys(row["code"][:2] for row in choices))
    ids = []
    for chapter in chapters:
        section = data["sections"].get(chapter)
        ids.append(f"group-{chapter}")
        if section:
            ids.append(f"section-{section}")
    ids = list(dict.fromkeys([*ids, "general-notes"]))
    blocks = []
    remaining = 36000
    omitted = []
    for key in ids:
        entry = data["notes"].get(key, {})
        body = entry.get("text", "").strip()
        if not body or len(body) > remaining:
            omitted.append(key)
            continue
        remaining -= len(body)
        blocks.append(f"{body}\nИсточник: {entry['source']}")
    limitation = ("\nНекоторые блоки примечаний не приложены: " + ", ".join(omitted)
                  + ". При существенной неопределённости запроси уточнение или воздержись от кода.") if omitted else ""
    return ("\n\n" + rules() + f"\nДата классификации: {day:%d.%m.%Y}.\n"
            "Примечания к возможным группам и разделам из локального справочника "
            "(сноски отдельных позиций могут требовать дополнительной сверки):\n"
            + "\n\n".join(blocks) + limitation)


def question_context(description, day=None):
    from .catalog_search import catalog_candidates

    day = day or classification_date()
    choices = catalog_candidates({"description": description}, day) if description else []
    return (classification_context(day, choices[:8]) + "\nВозможные позиции для уточнения (предварительный поиск):\n"
            + json.dumps(choices, ensure_ascii=False)
            + "\nСравни соседние ветви и спроси только признаки, которые меняют выбор кода. "
              "Если указана точная дата классификации, используй её вместо вопроса о времени года.")
