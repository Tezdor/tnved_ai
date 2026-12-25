"""Fresh apples have a seasonal branch, cider branch and cultivar splits."""
import re


STATE = "В каком виде представлены яблоки?"
STATES = ("Свежие или охлаждённые", "Замороженные", "Сушёные", "Другой вид переработки", "Не знаю")
PURPOSE = "Яблоки предназначены для производства сидра и поставляются навалом?"
PURPOSES = ("Да, для сидра навалом", "Нет", "Не знаю")
VARIETY = "К какому сорту относятся яблоки?"
VARIETIES = ("Голден Делишес или Гренни Смит", "Другой сорт", "Не знаю")


def apple_details(description, answers, vision=None):
    vision = vision if isinstance(vision, dict) else {}
    description_text = str(description or "").casefold().replace("ё", "е")
    text = f"{description_text} {vision.get('detected_product') or ''}".casefold().replace("ё", "е")
    if not re.search(r"\bяблок\w*\b|\bяблочн\w*\s+(?:плод\w*|фрукт\w*)\b", text):
        return None
    if re.search(r"\b(?:сок\w*|пюре|варень\w*|джем\w*|уксус\w*|пастил\w*|чипс\w*|компот\w*|пирог\w*|ароматизатор\w*)\b", text):
        return None
    inferred = {}
    # Avoid inferring commercial attributes or exact cultivar from a photo.
    for pattern, value in ((r"\b(?:свеж|охлажден)\w*", STATES[0]),
                           (r"\bзаморожен\w*", STATES[1]), (r"\bсушен\w*", STATES[2])):
        if re.search(pattern, description_text):
            inferred.setdefault(STATE, []).append(value)
    text = description_text
    if re.search(r"\b(?:для\s+сидра|для\s+производства\s+сидра)\b", text) and re.search(r"\bнавалом\b", text):
        inferred[PURPOSE] = [PURPOSES[0]]
    elif re.search(r"\b(?:столов\w*|десерт\w*|рознич\w*|для\s+еды|для\s+употребления\s+в\s+пищу)\b|\b(?:в\s+коробках|в\s+ящиках|фасован\w*)", text):
        inferred[PURPOSE] = [PURPOSES[1]]
    if re.search(r"голден\s*делишес|гренни\s*смит|golden\s*delicious|granny\s*smith", text):
        inferred[VARIETY] = [VARIETIES[0]]
    elif re.search(r"\b(?:антоновк\w*|гала|фуджи|айдаред|симиренко|ред\s+делишес)\b", text):
        inferred[VARIETY] = [VARIETIES[1]]
    result = {key: values[0] for key, values in inferred.items() if len(set(values)) == 1}
    for row in answers or []:
        if isinstance(row, dict) and row.get("question") in (STATE, PURPOSE, VARIETY):
            if row.get("answer") is not None:
                result[row["question"]] = row["answer"]
    return result


def cider_season(day):
    return (9, 16) <= (day.month, day.day) <= (12, 15)


def apple_questions(description, answers, day, vision=None):
    details = apple_details(description, answers, vision)
    if details is None:
        return []
    state = details.get(STATE)
    if state in STATES[1:-1]:
        return []
    required = []
    if state != STATES[0]:
        required.append({"question": STATE, "options": list(STATES)})
    if cider_season(day) and details.get(PURPOSE) not in PURPOSES[:-1]:
        required.append({"question": PURPOSE, "options": list(PURPOSES)})
    if (day.month >= 8 and details.get(VARIETY) not in VARIETIES[:-1]
            and not (cider_season(day) and details.get(PURPOSE) == PURPOSES[0])):
        required.append({"question": VARIETY, "options": list(VARIETIES)})
    if state != STATES[0]:
        for question in required[1:]:
            question["show_if"] = {"question": STATE, "answer": STATES[0]}
    return required



def merge_apple_questions(questions, description, day, vision=None):
    if apple_details(description, [], vision) is None:
        return questions
    required = apple_questions(description, [], day, vision)
    remaining = [
        question for question in questions or [] if isinstance(question, dict)
        and not re.search(
            r"\b(?:сорт\w*|сидр\w*|навалом|сезон\w*|месяц\w*|период\w*|дата\w*)\b"
            r"|\bв\s+каком\s+виде\b|\b(?:свеж\w*|заморож\w*|сушен\w*)\b",
            str(question.get("question", "")).casefold().replace("ё", "е"),
        )
    ]
    return required + remaining


def apple_allowed_codes(description, answers, day, vision=None):
    details = apple_details(description, answers, vision)
    if details is None:
        return None
    if details.get(STATE) != STATES[0]:
        return None
    cider = cider_season(day)
    if cider and details.get(PURPOSE) == PURPOSES[0]:
        return {"0808101000"}
    possible_cider = {"0808101000"} if cider and details.get(PURPOSE) not in PURPOSES[:-1] else set()
    suffixes = {1: "1", 2: "1", 3: "1", 4: "2", 5: "2", 6: "2", 7: "3"}
    if day.month in suffixes:
        return {"080810800" + suffixes[day.month]}
    special, other = ("5", "6") if day.month < 12 else ("7", "8")
    variety = details.get(VARIETY)
    codes = {"080810800" + special} if variety == VARIETIES[0] else (
        {"080810800" + other} if variety == VARIETIES[1] else {"080810800" + special, "080810800" + other}
    )
    return codes | possible_cider
