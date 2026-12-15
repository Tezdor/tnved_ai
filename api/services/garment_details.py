import re
from decimal import Decimal


WEIGHT_QUESTION = "Сколько весит один свитер или пуловер?"
WEIGHT_OPTIONS = ("Меньше 600 г", "600 г или больше", "Не знаю")
SWEATER = re.compile(r"\b(?:свитер|пуловер|джемпер)\w*")
TSHIRT = re.compile(r"\b(?:футболк|майк|фуфайк)\w*")
WOOL = re.compile(r"\bшерст\w*")
WOOL_SHARE = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d+)?)\s*(?:мас\.?\s*)?%\s+(?:овечь\w*\s+)?шерст\w*")
WEIGHT = re.compile(
    r"(?<![\d.,])(?P<value>\d+(?:[.,]\d+)?)\s*"
    r"(?P<unit>кг|килограмм\w*|г|грамм\w*)(?![\w/])"
)


def garment_heading(description):
    text = str(description or "").lower()
    if TSHIRT.search(text) and not re.search(r"\b(?:пиджак|блайзер|комплект|костюм)\w*", text):
        return "6109"
    if SWEATER.search(text) and not re.search(r"\b(?:комплект|костюм)\w*", text):
        return "6110"
    return None


def sweater_weight_relevant(description, answers):
    if garment_heading(description) != "6110":
        return False
    text = " ".join([str(description or ""), *(
        str(row.get("answer") or "") for row in answers if isinstance(row, dict)
    )]).lower()
    shares = [Decimal(m.replace(",", ".")) for m in WOOL_SHARE.findall(text)]
    return bool(WOOL.search(text)) and (not shares or any(share >= 50 for share in shares))


def sweater_is_heavy(description, answers):
    evidence = set()
    text = str(description or "").lower()
    for match in WEIGHT.finditer(text):
        before = text[max(0, match.start() - 32):match.start()]
        after = text[match.end():match.end() + 28]
        # A mass of the package, fabric density or an ambiguous range is not a garment weight.
        if (re.search(r"упаков|плотност|\bдо\s*$|\bот\s*$|\d\s*[-–—]\s*$", before)
                or re.match(r"\s*(?:/|на\s+м|[-–—]|с\s+упаков|упаков)", after)):
            continue
        value = Decimal(match["value"].replace(",", "."))
        grams = value * 1000 if match["unit"].startswith(("кг", "килограмм")) else value
        evidence.add(grams >= 600)
    for row in answers:
        if not isinstance(row, dict) or row.get("question") != WEIGHT_QUESTION:
            continue
        if row.get("answer") in WEIGHT_OPTIONS[:2]:
            evidence.add(row["answer"] == WEIGHT_OPTIONS[1])
    return next(iter(evidence)) if len(evidence) == 1 else None


def add_weight_question(questions, description):
    if not sweater_weight_relevant(description, []) or sweater_is_heavy(description, []) is not None:
        return questions
    questions = [q for q in questions or [] if not isinstance(q, dict)
                 or not re.search(r"\b(?:вес\w*|масс\w*)\b", str(q.get("question", "")).lower())]
    return [{"question": WEIGHT_QUESTION, "options": list(WEIGHT_OPTIONS)}, *questions]
