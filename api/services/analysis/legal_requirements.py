"""Documentary conditions explicitly marked in the tariff labels."""
import re
from functools import lru_cache

from .categorical_rules import labels_inventory


CONFIRMED = "Да, требуемое подтверждение имеется"
ABSENT = "Нет"
UNKNOWN = "Не знаю"

# General nomenclature notes (not tariff-rate footnotes).
# Only accept the marker together with corresponding language in the
# last-level label. The source transcription can lose superscripts.
NOTES = {
    1: (r"сероводород|температур", "сертификат заводских испытаний, подтверждающий требуемые условия"),
    2: (r"сероводород|температур", "паспорт машин и оборудования, подтверждающий требуемые условия"),
    3: (r"для .*?(?:транспорт|суд|самолет|авиац)", "подтверждение целевого назначения уполномоченным органом транспорта"),
    4: (r"медицинск|здравоохран", "подтверждение целевого назначения уполномоченным органом здравоохранения"),
    5: (r"для (?:производства|промышленной сборки|гражданских воздушных судов|авиационных двигателей|кожевенно-обувной промышленности)|предназначенн\w* для гражданских воздушных судов",
        "подтверждение целевого назначения уполномоченным органом промышленности"),
    6: (r"ветеринар|карантин|растени|семенн|посевн|инкубац", "подтверждение целевого назначения уполномоченным органом ветеринарии и защиты растений"),
    7: (r"экологическ", "документ, подтверждающий экологический класс транспортного средства"),
}


@lru_cache(maxsize=1)
def documentary_requirements():
    result = {}
    for code, row in labels_inventory().items():
        leaf = row["leaf_name"].casefold().replace("ё", "е")
        marker = re.search(r"(?<!\d)([1-7])\)\s*$", leaf)
        if marker:
            number = int(marker[1])
            if re.search(NOTES[number][0], leaf) or (number == 6 and code.startswith("04071")):
                result[code] = number
    return result


def document_question(number, code):
    label = re.sub(r"\s*\d\)$", "", labels_inventory()[code]["leaf_name"]).strip()
    return f"Для варианта «{label}» есть ли {NOTES[number][1]} (примечание {number} к ТН ВЭД ЕАЭС)?"


@lru_cache(maxsize=1)
def document_prompts():
    return {code: document_question(n, code) for code, n in documentary_requirements().items()}


def document_answers(answers):
    known = set(document_prompts().values())
    facts = {}
    for row in answers or []:
        if not isinstance(row, dict):
            continue
        prompt, value = row.get("question"), row.get("answer")
        if not isinstance(prompt, str) or prompt not in known or value not in (CONFIRMED, ABSENT, UNKNOWN):
            continue
        facts[prompt] = value if facts.get(prompt, value) == value else UNKNOWN
    return facts


def documentary_status(code, facts):
    number = documentary_requirements().get(code)
    if number is None:
        return None, None
    answer = facts.get(document_prompts()[code])
    if answer == CONFIRMED:
        return None, None
    if answer == ABSENT:
        return number, None
    return None, number


def documentary_questions(choices, answers, description=""):
    if not choices:
        return []
    heading = choices[0]["code"][:4]
    facts = document_answers(answers)
    text = str(description or "").casefold().replace("ё", "е")
    result = {}
    for row in choices:
        code = row["code"]
        number = documentary_requirements().get(code)
        if not number or not code.startswith(heading) or not re.search(NOTES[number][0], text):
            continue
        if number == 5:
            label = labels_inventory()[code]["leaf_name"].casefold().replace("ё", "е")
            purpose = re.search(NOTES[number][0], label)
            if purpose and purpose[0] not in text:
                continue
            if "для производства" in label:
                target = label.split("для производства", 1)[1].strip().split()[0].rstrip("5)")
                if target not in text:
                    continue
        prompt = document_prompts()[code]
        if prompt not in facts:
            result[prompt] = {"question": prompt, "options": [CONFIRMED, ABSENT, UNKNOWN]}
    return list(result.values())
