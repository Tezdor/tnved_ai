import re


ROAST = "Кофе обжарен?"
CAFFEINE = "Кофе с кофеином или декофеинизированный?"
FORM = "В каком виде представлен кофе?"
SPECIES = "Какой вид кофе?"
OPTIONS = {
    ROAST: ("Обжаренный", "Необжаренный", "Не знаю"),
    CAFFEINE: ("С кофеином", "Без кофеина", "Не знаю"),
    FORM: ("В зернах", "Молотый", "Не знаю"),
    SPECIES: ("Арабика", "Робуста", "Прочий или смесь", "Не знаю"),
}


def details(description, answers):
    text = str(description or "").casefold().replace("ё", "е")
    if not re.match(r"^\s*кофе\b", text) or re.search(
        r"\b(?:растворим\w*|экстракт\w*|напиток\w*|заменител\w*|шелух\w*|капсул\w*)\b", text
    ):
        return None
    facts = {}
    if re.search(r"\b(?:необжаренн\w*|нежарен\w*|зелен\w*)\b", text):
        facts[ROAST] = OPTIONS[ROAST][1]
    elif re.search(r"\b(?:обжаренн\w*|жарен\w*)\b", text):
        facts[ROAST] = OPTIONS[ROAST][0]
    if re.search(r"\b(?:без кофеина|декофеинизирован\w*)\b", text):
        facts[CAFFEINE] = OPTIONS[CAFFEINE][1]
    elif re.search(r"\bс кофеином\b", text):
        facts[CAFFEINE] = OPTIONS[CAFFEINE][0]
    if re.search(r"\b(?:молот\w*)\b", text):
        facts[FORM] = OPTIONS[FORM][1]
    elif re.search(r"\b(?:в зернах|зернов\w*)\b", text):
        facts[FORM] = OPTIONS[FORM][0]
    # Do not assume a single species merely from the word arabica/robusta
    # when a blend is described.
    species = [option for option, pattern in zip(OPTIONS[SPECIES][:2], (r"\bарабик\w*\b", r"\bробуст\w*\b"))
               if re.search(pattern, text)]
    if len(species) == 1 and not re.search(r"\b(?:смесь|смеси|купаж\w*)\b", text):
        facts[SPECIES] = species[0]
    elif len(species) == 2 or re.search(r"\b(?:смесь|смеси|купаж\w*)\b", text):
        facts[SPECIES] = OPTIONS[SPECIES][2]
    for row in answers or []:
        if isinstance(row, dict) and row.get("question") in OPTIONS and row.get("answer"):
            key = row["question"]
            answer = row["answer"]
            # Contradictory confirmed evidence requires clarification.
            if key in facts and facts[key] != answer:
                facts[key] = OPTIONS[key][-1]
            else:
                facts[key] = answer
    return facts


def questions(description, answers):
    facts = details(description, answers)
    if facts is None:
        return []
    required = [ROAST, CAFFEINE]
    if facts.get(ROAST) != OPTIONS[ROAST][1]:
        required.append(FORM)
    if facts.get(ROAST) != OPTIONS[ROAST][0] or facts.get(FORM) != OPTIONS[FORM][1]:
        required.append(SPECIES)
    return [{"question": key, "options": list(OPTIONS[key])} for key in required
            if facts.get(key) not in OPTIONS[key][:-1]]


def allowed_codes(description, answers):
    facts = details(description, answers)
    if facts is None:
        return None
    roasted = facts.get(ROAST)
    caffeine = facts.get(CAFFEINE)
    form = facts.get(FORM)
    species = facts.get(SPECIES)
    prefixes = []
    for roast, caffeinated, prefix in (
        (OPTIONS[ROAST][1], OPTIONS[CAFFEINE][0], "090111"),
        (OPTIONS[ROAST][1], OPTIONS[CAFFEINE][1], "090112"),
        (OPTIONS[ROAST][0], OPTIONS[CAFFEINE][0], "090121"),
        (OPTIONS[ROAST][0], OPTIONS[CAFFEINE][1], "090122"),
    ):
        if roasted in OPTIONS[ROAST][:-1] and roasted != roast:
            continue
        if caffeine in OPTIONS[CAFFEINE][:-1] and caffeine != caffeinated:
            continue
        if roast == OPTIONS[ROAST][0] and form != OPTIONS[FORM][0]:
            prefixes.append(prefix + "0009")
            if form == OPTIONS[FORM][1]:
                continue
        suffixes = {"0001", "0002", "0008" if roast == OPTIONS[ROAST][0] else "0009"}
        if species in OPTIONS[SPECIES][:-1]:
            suffixes = {("0001", "0002", "0008" if roast == OPTIONS[ROAST][0] else "0009")[OPTIONS[SPECIES].index(species)]}
        prefixes.extend(prefix + suffix for suffix in suffixes)
    return set(prefixes)


def merge_questions(existing, description):
    if details(description, []) is None:
        return existing
    expected = questions(description, [])
    return expected + [row for row in existing or [] if isinstance(row, dict) and not re.search(
        r"\b(?:обжар\w*|кофеин\w*|декофеиниз\w*|зерн\w*|молот\w*|сорт\w*|арабик\w*|робуст\w*|вид\s+кофе)\b",
        str(row.get("question", "")).casefold().replace("ё", "е")
    )]
