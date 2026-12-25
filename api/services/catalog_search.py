import csv
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .analysis.catalog import catalog_periods, classification_date
from .analysis.seasonal import in_season
from .analysis.quantitative_rules import product_facts, incompatible_bounds, residual_conflict
from .analysis.product_constraints import rule_selection
from .analysis.coffee_details import allowed_codes as coffee_codes
from .analysis.categorical_rules import categorical_facts, categorical_status
from .analysis.legal_requirements import document_answers, documentary_status
from .analysis.complex_product_rules import decision as complex_decision, confirmed_material
from .apple_details import apple_allowed_codes, apple_details, STATE, STATES
from .classification_context import classification_context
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
    apple_codes = apple_allowed_codes(description, answers, day, vision)
    apple = apple_details(description, answers, vision)
    processed_apple = apple is not None and apple.get(STATE) in STATES[1:-1]
    # Explicitly fresh produce should be compared inside the corresponding
    # fresh-product branch, rather than against prepared or frozen products.
    fresh_prefix = None
    product_text = str(description or "").casefold().replace("ё", "е")
    if re.search(r"^\s*(?:свеж|охлажден)\w*\s+", product_text) and not re.search(
        r"\b(?:заморож|сушен|консерв|марин|сок|пюре|смесь|салат|соус|паста|суп|начинк)\w*", product_text
    ):
        for pattern, prefix in (
            (r"\b(?:томат|помидор)\w*", "0702"),
            (r"\bогур\w*", "07070005"),
            (r"\bкорнишон\w*", "0707009000"),
            (r"\b(?:сладк\w*\s+перец|перец\s+сладк\w*|болгарск\w*\s+перец)\b", "0709601"),
            (r"\bкартофел\w*", "0701"),
            (r"\bгруш\w*", "080830"),
        ):
            if re.search(pattern, product_text):
                if fresh_prefix:
                    fresh_prefix = None
                    break
                fresh_prefix = prefix
    facts = product_facts(description, answers)
    selected, _ = rule_selection(description, facts)
    coffee = coffee_codes(description, answers)
    if coffee is not None:
        selected = coffee
    complex_codes, _ = complex_decision(description, answers, day)
    if complex_codes is not None:
        selected = complex_codes
    categories = categorical_facts(description, answers)
    categories.update(confirmed_material(description, answers, day, complex_codes))
    documents = document_answers(answers)
    ranked = []
    for code, name, terms, leaf_terms in rows:
        if not in_season(code, day) or incompatible_bounds(code, facts) or residual_conflict(code, facts, day)[0]:
            continue
        if categorical_status(code, categories, day)[0] or documentary_status(code, documents)[0]:
            continue
        if isinstance(selected, str) and not code.startswith(selected):
            continue
        if isinstance(selected, set) and code not in selected:
            continue
        if apple_codes is not None and code not in apple_codes:
            continue
        if processed_apple and code.startswith("080810"):
            continue
        if fresh_prefix and not code.startswith(fresh_prefix):
            continue
        if bearing_prefix and not code.startswith(bearing_prefix):
            continue
        if complex_codes is None and ((chapter and not code.startswith(chapter)) or (heading and not code.startswith(heading))):
            continue
        if code.startswith("6110"):
            requires_weight = bool(re.search(r"600\s*г\s+или\s+более", name))
            if requires_weight and heavy is not True:
                continue
            if heading == "611011" and heavy is True and not requires_weight:
                continue
        overlap = query & terms
        toner_candidate = bool(facial_toner and code.startswith("330499"))
        if not (overlap or toner_candidate or bearing_prefix or apple_codes or fresh_prefix or selected) or not any(start <= day and (end is None or day <= end)
                                  for start, end in periods.get(code, ())):
            continue
        score = sum(math.log1p(len(rows) / frequencies[term])
                    * (1.7 if term in leaf_terms else 1) for term in overlap)
        ranked.append((not toner_candidate, -score, code, name))
    return [{"code": code, "name": name} for _, _, code, name in sorted(ranked)[:LIMIT]]


def add_catalog_choices(prompt, product_data):
    choices = product_data.get("catalog_candidates")
    day = classification_date(product_data.get("classification_date"))
    prompt += classification_context(day, choices or [])
    if product_data.get("verified_measurements"):
        prompt += "\nПодтверждённые числовые характеристики (в приведённых единицах): " + json.dumps(
            product_data["verified_measurements"], ensure_ascii=False
        )
    for key, title in (("verified_categories", "Подтверждённые категориальные признаки"),
                       ("documentary_answers", "Ответы о юридически необходимых подтверждениях")):
        if product_data.get(key):
            prompt += "\n" + title + ": " + json.dumps(product_data[key], ensure_ascii=False)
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
