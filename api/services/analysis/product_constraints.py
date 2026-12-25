import re
from dataclasses import dataclass
from decimal import Decimal

from .quantitative_rules import FEATURES, numeric_question, product_facts, shared_missing_features


@dataclass(frozen=True)
class Rule:
    pattern: str
    prefix: str
    required: tuple
    select: object


def generator(facts):
    power = facts["apparent_power"]
    for limit, code in (
        ("7.5", "8501613000"), ("75", "8501617000"),
        ("375", "8501620000"), ("750", "8501630000"),
    ):
        if power <= Decimal(limit):
            return {code}
    return {"8501640000"}


def relay(facts):
    if facts["voltage"] > 1000:
        # Position 8536 is limited to 1000 V; no guessing a different heading.
        return None
    if facts["voltage"] > 60:
        return {"8536490000"}
    if "current" not in facts:
        return {"8536411000", "8536419000"}
    return {"8536411000" if facts["current"] <= 2 else "8536419000"}


def powdered_milk(facts):
    fat = facts["fat"]
    package = facts["package_mass"]
    if fat > 100:
        return None
    if fat <= Decimal("1.5"):
        return {"0402101100" if package <= 2500 else "0402101900"}
    if fat <= 27:
        return {"0402211100" if package <= 2500 else "0402211800"}
    return {"0402219100" if package <= 2500 else "0402219900"}


def antique(facts):
    age = facts["age"]
    if age <= 100:
        return None
    return {"9706100000" if age > 250 else "9706900000"}


def paper(facts):
    weight = facts["grammage"]
    if not 40 <= weight <= 150:
        return None
    for limit, code in ((60, "4802551500"), (75, "4802552500"), (80, "4802553000")):
        if weight < limit:
            return {code}
    return {"4802559000"}


RULES = (
    Rule(r"^\s*(?:сухое молоко|молоко сухое)\s*,?\s*без добавления сахара и других подслащивающих веществ\b",
         "0402", ("fat", "package_mass"), powdered_milk),
    Rule(r"^\s*антиквариат(?:\s*[,.:]|\s*$)", "9706", ("age",), antique),
    Rule(r"^\s*(?:электрический\s+)?(?:генератор|альтернатор)\s+переменн\w+\s+ток\w*\b",
         "85016", ("apparent_power",), generator),
    Rule(r"^\s*(?:электромагнитн\w*\s+)?реле\b(?!\s+(?:времени|полупроводниковое|тепловое|защиты))",
         "85364", ("voltage",), relay),
    Rule(r"^\s*бумага\s+немелованная\s+для\s+(?:письма|печати)\s+в\s+рулонах\s*,?\s*"
         r"(?:без волокон механического или химико-механического получения|100% химическая целлюлоза)\b",
         "480255", ("grammage",), paper),
)


def relevant_rule(description):
    text = str(description or "").casefold().replace("ё", "е")
    if re.search(r"\b(?:запчаст\w*|комплект\w*|часть|части|двигатель|генераторная установка|комбинированн\w*)\b", text):
        return None
    return next((rule for rule in RULES if re.search(rule.pattern, text)), None)


def rule_selection(description, facts):
    rule = relevant_rule(description)
    if rule is None:
        return None, []
    missing = [key for key in rule.required if key not in facts]
    if rule.prefix == "85364" and facts.get("voltage", Decimal(0)) <= 60 and "current" not in facts:
        missing.append("current")
    if missing:
        return rule.prefix, missing
    return rule.select(facts), []


def rule_questions(description, answers):
    _, missing = rule_selection(description, product_facts(description, answers))
    return [numeric_question(key) for key in missing]


def merge_rule_questions(questions, description, choices=()):
    required = rule_questions(description, [])
    if not required and relevant_rule(description) is None:
        facts = product_facts(description, [])
        required = [numeric_question(key) for key in shared_missing_features(choices, facts)]
    if not required:
        return questions
    prompts = {q["question"] for q in required}
    keys = [key for key, feature in FEATURES.items() if feature.question in prompts]
    return required + [
        row for row in questions or [] if isinstance(row, dict)
        and not any(re.search(FEATURES[key].attribute, str(row.get("question", "")).casefold().replace("ё", "е")) for key in keys)
    ]
