import re


TYPE_QUESTION = "Какого типа подшипник?"
HOUSING_QUESTION = "Подшипник поставляется в сборе с корпусом?"
SUBTYPE_QUESTION = "Какого подтипа роликовый подшипник?"
TYPE_OPTIONS = ("Шариковый", "Роликовый", "Подшипник скольжения", "Не знаю")
HOUSING_OPTIONS = ("Да, в сборе с корпусом", "Нет, без корпуса", "Не знаю")
ROLLER_SUBTYPES = {
    "Конический": (r"\bконическ\w*", "848220"),
    "Сферический": (r"\bсферическ\w*", "848230"),
    "Игольчатый": (r"\bигольчат\w*", "848240"),
    "С цилиндрическими роликами": (r"\bцилиндрическ\w*\s+ролик\w*|\bролик\w*\s+цилиндрическ\w*", "848250"),
}
SUBTYPE_OPTIONS = (*ROLLER_SUBTYPES, "Не знаю")


def bearing_details(description, answers, vision=None):
    vision = vision if isinstance(vision, dict) else {}
    text = " ".join(str(value or "").casefold() for value in (description, vision.get("detected_product")))
    if not re.search(r"\bподшипник\w*\b", text) or re.search(
        r"\bкорпус\w*\s+(?:для\s+)?(?:(?:шарикового|роликового) )?подшипник\w*|\bкомплект\w*\s+подшипник\w*", text
    ):
        return None

    kinds = {
        option for option, pattern in zip(TYPE_OPTIONS, (r"\bшариков\w*", r"\b(?:роликов|игольчат)\w*", r"\bскольжения\b"))
        if re.search(pattern, text)
    }
    kind = kinds.pop() if len(kinds) == 1 and not re.search(r"\b(?:неизвест\w*|не\s+(?:знаю|указан\w*))", text) else None
    housing = None
    if re.search(r"\bбез\s+корпуса\b", text):
        housing = HOUSING_OPTIONS[1]
    elif re.search(r"\b(?:в\s+сборе\s+с\s+корпусом|в\s+корпусе|с\s+корпусом)\b", text):
        housing = HOUSING_OPTIONS[0]

    by_question = {
        row.get("question"): row.get("answer") for row in answers if isinstance(row, dict)
        and isinstance(row.get("question"), str)
    }
    kind = by_question.get(TYPE_QUESTION, kind)
    if kind == "Роликовый (в том числе игольчатый)":
        kind = TYPE_OPTIONS[1]
    housing = by_question.get(HOUSING_QUESTION, housing)
    subtypes = [
        option for option, (pattern, _) in ROLLER_SUBTYPES.items()
        if re.search(pattern, text)
    ]
    subtype = subtypes[0] if len(subtypes) == 1 and not re.search(
        r"\b(?:подтип|тип\s+ролик\w*)\s+(?:неизвест\w*|не\s+указан\w*)", text
    ) else None
    subtype = by_question.get(SUBTYPE_QUESTION, subtype)
    return (
        kind if kind in TYPE_OPTIONS[:-1] else None,
        housing if housing in HOUSING_OPTIONS[:-1] else None,
        subtype if kind == TYPE_OPTIONS[1] and isinstance(subtype, str) and subtype in ROLLER_SUBTYPES else None,
    )


def add_bearing_questions(questions, description, vision=None):
    details = bearing_details(description, [], vision)
    if details is None:
        return questions

    kind, housing, subtype = details
    required = [
        {"question": question, "options": list(options)}
        for value, question, options in zip((kind, housing), (TYPE_QUESTION, HOUSING_QUESTION), (TYPE_OPTIONS, HOUSING_OPTIONS))
        if value is None
    ]
    if kind in (None, TYPE_OPTIONS[1]) and housing != HOUSING_OPTIONS[0] and subtype is None:
        question = {"question": SUBTYPE_QUESTION, "options": list(SUBTYPE_OPTIONS)}
        if kind is None:
            question["show_if"] = {"question": TYPE_QUESTION, "answer": TYPE_OPTIONS[1]}
        required.append(question)
    other_questions = [
        question for question in questions or [] if isinstance(question, dict)
        and not re.search(
            r"\bкорпус\w*\b|\b(?:подтип|тип|вид)\w*\s+(?:(?:этого|роликового)\s+)?подшипник\w*\b",
            str(question.get("question", "")).casefold(),
        )
    ]
    return required + other_questions


def bearing_code_prefix(details):
    if not details or None in details[:2]:
        return None
    kind, housing, subtype = details
    if kind == TYPE_OPTIONS[2]:
        return "8483308" if housing == HOUSING_OPTIONS[1] else "848330"
    if housing == HOUSING_OPTIONS[0]:
        return "848320"
    if kind == TYPE_OPTIONS[0]:
        return "848210"
    return ROLLER_SUBTYPES[subtype][1] if subtype else None
