import csv
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .analysis.catalog import catalog_periods
from .bearing_details import bearing_code_prefix, bearing_details
from .garment_details import garment_heading, sweater_is_heavy, sweater_weight_relevant


ALIASES = {
    "футболк": "майки фуфайки нательные",
    "рубашк": "рубашки сорочки",
    "хлопок": "хлопчатобумажной",
    "хлопков": "хлопчатобумажной",
    "трикотаж": "трикотажные",
    "оптоволокон": "волоконно оптические",
    "стекловолокон": "стеклянные волокна",
    "ноутбук": "портативные вычислительные машины",
    "телевизор": "телевизионная аппаратура",
    "свитер": "джемперы пуловеры",
    "кроссов": "спортивная обувь",
}
LABELS = Path(__file__).resolve().parents[1] / "data" / "tnved_labels.csv"
LIMIT = 16
GARMENT = re.compile(
    r"\b(?:футболк|майк|рубашк|сорочк|блуз|плать|брюк|юбк|пиджак|куртк|"
    r"халат|свитер|джемпер|толстовк|одежд|шорт|пальто|перчат|носк)\w*"
)
CONSTRUCTION = re.compile(
    r"\b(?P<negation>не\s*(?:из\s+)?)?"
    r"(?P<kind>трикотаж\w*|вязан\w*|ткан(?:ый|ая|ое|ые|ого|ой|ых|ую|ым|ыми|ом))\b"
)


def words(text):
    return re.findall(r"[а-яa-z]{4,}", str(text).lower().replace("ё", "е"))


def roots(text):
    return {word[:5] for word in words(text)}


def garment_chapter(description, answers, vision):
    # Apply the rule only to a garment, not to rolls of knitted fabric or other goods.
    garment_text = f"{description or ''} {vision.get('detected_product') or ''}".lower()
    if not GARMENT.search(garment_text):
        return None

    explicit = " ".join(
        str(value or "") for value in [
            description,
            *(answer.get("answer") for answer in answers if isinstance(answer, dict)),
        ]
    ).lower()
    if re.search(r"\b(?:неизвестно|неясно|не\s+указано)\b", explicit):
        return None
    evidence = set()
    for match in CONSTRUCTION.finditer(explicit):
        knitted = match["kind"].startswith(("трикотаж", "вязан"))
        if match["negation"]:
            # The nomenclature explicitly uses “нетрикотажные” for chapter 62.
            if knitted:
                evidence.add("62")
        else:
            evidence.add("61" if knitted else "62")
    return next(iter(evidence)) if len(evidence) == 1 else None


@lru_cache(maxsize=1)
def search_index():
    with LABELS.open(encoding="utf-8", newline="") as stream:
        rows = [(r["code"], r["full_name"], roots(r["full_name"]), roots(r["leaf_name"]))
                for r in csv.DictReader(stream)]
    return rows, Counter(term for _, _, terms, _ in rows for term in terms)


def catalog_candidates(data, day):
    vision = data.get("vision_data")
    vision = vision if isinstance(vision, dict) else {}
    answers = data.get("answers")
    answers = answers if isinstance(answers, list) else []
    bearing_prefix = bearing_code_prefix(bearing_details(data.get("description"), answers, vision))
    chapter = garment_chapter(data.get("description"), answers, vision)
    description = data.get("description")
    heading = garment_heading(description) if chapter != "62" else None
    if heading == "6110" and re.search(r"\bовечь\w*\s+шерст\w*", str(description).lower()):
        heading = "611011"
    weight_relevant = sweater_weight_relevant(description, answers)
    heavy = sweater_is_heavy(description, answers) if weight_relevant else None
    text = " ".join(str(value or "") for value in [
        data.get("description"),
        *(answer.get("answer") for answer in answers if isinstance(answer, dict)),
        *(vision.get(key) for key in ("detected_product", "material", "purpose")),
    ])
    original_words = words(text)
    facial_toner = (
        re.search(r"\bтоник\w*\b", text, re.IGNORECASE)
        and re.search(r"\b(?:лиц[аоуе]|кож[аиуе])\b", text, re.IGNORECASE)
    )
    query = roots(text + " " + " ".join(
        expanded for prefix, expanded in ALIASES.items()
        if any(word.startswith(prefix) for word in original_words)
    ))
    rows, frequencies = search_index()
    periods = catalog_periods()
    ranked = []
    for code, name, terms, leaf_terms in rows:
        if bearing_prefix and not code.startswith(bearing_prefix):
            continue
        if (chapter and not code.startswith(chapter)) or (heading and not code.startswith(heading)):
            continue
        if code.startswith("6110"):
            requires_weight = bool(re.search(r"600\s*г\s+или\s+более", name))
            if requires_weight and heavy is not True:
                continue
            if heading == "611011" and heavy is True and not requires_weight:
                continue
        overlap = query & terms
        toner_candidate = bool(facial_toner and code.startswith("330499"))
        if not (overlap or toner_candidate or bearing_prefix) or not any(start <= day and (end is None or day <= end)
                                  for start, end in periods.get(code, ())):
            continue
        score = sum(math.log1p(len(rows) / frequencies[term])
                    * (1.7 if term in leaf_terms else 1) for term in overlap)
        ranked.append((not toner_candidate, -score, code, name))
    return [{"code": code, "name": name} for _, _, code, name in sorted(ranked)[:LIMIT]]


def add_catalog_choices(prompt, product_data):
    choices = product_data.get("catalog_candidates")
    if choices is None:
        return prompt
    return (
        prompt + "\n\nСправочник ТН ВЭД ЕАЭС. Для поля tnved_code разрешены только "
        "десятизначные значения code из списка ниже. Копируй номер целиком. "
        "Сопоставь характеристики товара с наименованием. Если подходящей позиции "
        "нет или данных недостаточно, верни tnved_code равным \"-\". "
        "Не вычисляй и не дополняй коды. Ставки и налоги не рассчитывай.\n"
        + json.dumps(choices, ensure_ascii=False)
    )
