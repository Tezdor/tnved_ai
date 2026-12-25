"""Scoped products. OPI 2(a), sections XV/XVI, EEC Board decision 122 (18.07.2014)."""
import re
from decimal import Decimal

from ..bearing_details import bearing_details, TYPE_OPTIONS, HOUSING_OPTIONS, TYPE_QUESTION, HOUSING_QUESTION
from .quantitative_rules import normalize
from .production_rules import production_decision
from .compound_rules import ask, notice, response, YES, NO
from .legal_requirements import CONFIRMED, ABSENT, document_question

BRACKET = "Это настенный кронштейн из недрагоценного металла (например, стали или алюминия), без электропривода?"
ASSEMBLY = "Все необходимые узлы представлены вместе, без лишних запасных частей, и для получения готовой машины нужна только сборка без доработки деталей?"
PUMP = "Это погружной центробежный насос для жидкости без расходомера и без устройства для его установки?"
STAGES = "У насоса одна ступень (нет — несколько ступеней)?"
LATHE = "Какой это горизонтальный металлорежущий токарный станок?"
LATHES = ("Без ЧПУ", "Многоцелевой с ЧПУ", "Другой тип")
DEDICATED = "Это отдельная готовая часть исключительно или преимущественно жидкостного насоса, без самостоятельной функции, из металла?"
HOUSING = "Это отдельный пустой корпус для шарикового или роликового подшипника?"
PURPOSE = "Каково назначение отдельно поставляемой детали?"
REGULAR = "Обычное применение, без специального назначения"
AUTO = "Промышленная сборка автотранспорта позиций 8701–8705, его узлов и агрегатов"
AIR = "Производство авиационных двигателей"
USES = (REGULAR, AUTO, AIR)
BALL = "Каковы наибольший наружный диаметр и, при необходимости, стоимость шарикового подшипника без корпуса?"
BANDS = ("До 30 мм включительно", "Свыше 30 мм, до 2,2 евро за кг брутто включительно на условиях франко-границы страны ввоза",
         "Свыше 30 мм, дороже 2,2 евро за кг брутто на тех же условиях")
STEEL = "Это отдельный стандартный крепёж из стали, без иных материалов и специальных функций?"
WASHER = "Шайба пружинная или стопорная?"
BOLT = "Это обычный стальной болт с наружной шестигранной головкой, без шлица, не из нержавеющей стали, диаметром свыше 6 мм, не для железнодорожных путей?"
STRENGTH = "Каков предел прочности болта на растяжение по документации?"
LIMITS = ("Менее 800 МПа", "800 МПа или более")
BALL_CODES = (("8482101009","8482101001","8482101002"),
              ("8482109001",)*3, ("8482109008","8482109002","8482109003"))
ROLLERS = {
    "Игольчатый": ("8482400009","8482400001",None),
    "Сферический": ("8482300009",None,"8482300001"),
    "Конический": ("8482200009","8482200001","8482200002"),
    "С цилиндрическими роликами": ("8482500009","8482500001","8482500002"),
}


def purpose(answers, codes):
    use = response(answers, PURPOSE, USES)
    if not use:
        return set(), [ask(PURPOSE, USES)]
    code = codes[USES.index(use)]
    if not code:
        return set(), [notice("Для указанного назначения нужна отдельная проверка условий применения кода.")]
    return {code}, []


def bearing_questions(description, vision=None):
    details = bearing_details(description, [], vision)
    if not details:
        return []
    kind, housing, _ = details
    if housing == HOUSING_OPTIONS[0] or kind == TYPE_OPTIONS[2]:
        return []
    result = [ask(PURPOSE, USES)]
    if kind in (None, TYPE_OPTIONS[0]):
        result.append(ask(BALL, BANDS))
        if not kind:
            result[-1]["show_if"] = {"question": TYPE_QUESTION, "answer": TYPE_OPTIONS[0]}
    if not housing:
        result[0]["show_if"] = {"question": HOUSING_QUESTION, "answer": HOUSING_OPTIONS[1]}
        if len(result) > 1:
            result[-1]["also_if"] = {"question": HOUSING_QUESTION, "answer": HOUSING_OPTIONS[1]}
    return result


def bearing_selection(text, answers, details):
    kind, housing, subtype = details
    if None in (kind, housing) or kind == TYPE_OPTIONS[2]:
        return None
    if housing == HOUSING_OPTIONS[0]:
        return {"8483200000"}, []
    if kind == TYPE_OPTIONS[1]:
        return purpose(answers, ROLLERS[subtype]) if subtype else None
    band = response(answers, BALL, BANDS)
    if not band:
        return set(), [ask(BALL, BANDS)]
    sizes = re.findall(r"наружн\w* диаметр\w*\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*мм\b", text)
    over = re.search(r"наружн\w* диаметр\w*\s*(?:свыше|более|больше|>)\s*30\s*мм",text)
    if (over and band == BANDS[0]) or any((Decimal(x.replace(",", ".")) <= 30) != (band == BANDS[0]) for x in sizes):
        return set(), [notice("Ответ противоречит наружному диаметру в описании.")]
    if band == BANDS[1]:
        return {"8482109001"}, []
    return purpose(answers, BALL_CODES[BANDS.index(band)])


def technical(text, prompt, yes, no, answers):
    found = {value for value, pat in ((YES, yes), (NO, no)) if re.search(pat, text)}
    if any(isinstance(a, dict) and a.get("question") == prompt for a in answers or []):
        found.add(response(answers, prompt))
    return next(iter(found)) if len(found) == 1 else None


def industrial_decision(description, answers):
    text = re.sub(r"^название\s*:\s*", "", normalize(description))
    if re.search(r"\b(?:игрушечн\w*|макет\w*|муляж\w*)\b", text):
        return None
    if re.match(r"^(?:(?:настенн\w*|наклонн\w*|поворотн\w*|металлическ\w*|стальн\w*) )*(?:кронштейн|держатель)\b", text):
        if not re.search(r"\b(?:телевизор\w*|монитор\w*|тв|кондиционер\w*|свч|микроволнов\w*)\b", text):
            return set(), [notice("Уточните материал, способ крепления и назначение кронштейна. Для детали машины требуется проверить её функцию.")]
        if re.search(r"\b(?:потолочн\w*|настольн\w*|напольн\w*|пластиков\w*|с электроприводом|не настенн\w*)\b", text):
            return set(), [notice("Уточните конструкцию и материал. Правило о металлическом настенном креплении неприменимо без проверки.")]
        if response(answers, BRACKET) == YES:
            return {"8302500000"}, []
        return set(), [ask(BRACKET)]
    if re.match(r"^(?:пустой )?корпус (?:для )?(?:(?:шарикового|роликового) )?подшипника\b", text):
        if re.search(r"\bсо встроенным (?:шариковым|роликовым) подшипником\b", text):
            return {"8483200000"}, []
        if response(answers, HOUSING) != YES or re.search(r"\bсо встроенным\b", text):
            return set(), [ask(HOUSING), ask(PURPOSE, USES)]
        return purpose(answers, ("8483303209",None,"8483303201"))
    if re.match(r"^(?:рабочее колесо|крыльчатка|корпус) (?:для )?(?:центробежного |жидкостного )?насоса\b", text):
        if response(answers, DEDICATED) != YES or re.search(r"\b(?:керамик\w*|пластмасс\w*)", text):
            return set(), [ask(DEDICATED), ask(PURPOSE, USES)]
        return purpose(answers, ("8413910008","8413910001",None))
    if re.match(r"^(?:(?:стальн\w*|пружинн\w*|стопорн\w*|плоск\w*|шестигранн\w*) )*(?:шайба|болт)\b", text):
        if re.search(r"\b(?:резинов\w*|алюмини\w*|пластик\w*|медн\w*|уплотнительн\w*|хоккейн\w*)\b", text):
            return set(), [notice("Нужна проверка материала и функции. Обычный стальной крепёж не подтверждён.")]
        if re.search(r"\bшайба\b",text.split(",")[0]) and not re.search(r"\bболт\b", text):
            lock = technical(text, WASHER, r"\b(?:стопорная|пружинная)\b", r"\bобычная плоская\b", answers)
            missing = [] if response(answers, STEEL) == YES else [ask(STEEL)]
            if not lock:
                missing.append(ask(WASHER))
            codes = ("7318210009","7318210001",None) if lock == YES else ("7318220008","7318220001","7318220002")
            selected, other = purpose(answers, codes)
            return (set(), missing + other) if missing else (selected, other)
        if re.search(r"\b(?:нержавеющ\w*|железнодорожн\w*|с шестигранным шлицем|без головки|[мm][1-6])\b",text):
            return set(), [notice("Для этого болта проверьте материал, форму головки, обработку и специальное назначение.")]
        missing = [] if response(answers, BOLT) == YES else [ask(BOLT)]
        values = re.findall(r"(?:предел прочности(?: на растяжение)?|прочность на растяжение)\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*мпа\b", text)
        limits = {LIMITS[int(Decimal(x.replace(",", ".")) >= 800)] for x in values}
        if any(isinstance(a, dict) and a.get("question")==STRENGTH for a in answers or []):
            limits.add(response(answers, STRENGTH, LIMITS))
        if len(limits) != 1 or None in limits:
            missing.append(ask(STRENGTH, LIMITS))
        if missing:
            return set(), missing
        return ({"7318158100"} if limits.pop()==LIMITS[0] else {"7318158900"}), []
    details = bearing_details(text, answers or [])
    if details:
        original = bearing_details(text, [])
        if any(a and b and a != b for a,b in zip(original,details)):
            return set(), [notice("Уточните противоречивые сведения о типе и корпусе подшипника.")]
        return bearing_selection(text, answers, details)
    production = production_decision(text, answers)
    if production is not None:
        return production
    pump = re.match(r"^(?:(?:погружной|центробежный|промышленный|одноступенчатый|многоступенчатый|разобранный) )*насос\b", text)
    lathe = re.match(r"^(?:(?:горизонтальный|металлорежущий|токарный|разобранный) )*станок\b", text) and "токарн" in text
    split = re.search(r"\b(?:разобран\w*|несобран\w*|некомплектн\w*|незавершенн\w*|по частям|частями|для сборки|без двигателя|отдельными партиями|разными партиями)\b", text)
    if split and not (pump or lathe) and re.search(r"\b(?:станок|машина|оборудование|конвейер|экскаватор)\b", text):
        return set(), [notice("Уточните функцию машины, перечень узлов и способ поставки. Проверьте основные свойства готового изделия по ОПИ 2(а).")]
    if not pump and not lathe:
        return None
    missing = []
    if split and (response(answers, ASSEMBLY) != YES or re.search(
            r"\b(?:разными партиями|отдельными партиями|без двигателя|требуется доработка|некомплектн\w*)\b",text)):
        missing.append(ask(ASSEMBLY))
    if pump:
        if response(answers, PUMP) != YES or re.search(r"\b(?:поршнев\w*|поверхностн\w*|вакуумн\w*|керамическ\w*|с расходомером)\b",text):
            missing.append(ask(PUMP))
        stages = technical(text, STAGES, r"\bодноступенчат\w*", r"\bмногоступенчат\w*", answers)
        if not stages:
            missing.append(ask(STAGES))
        code = "8413702100" if stages == YES else "8413702900"
    else:
        kind = response(answers, LATHE, LATHES)
        if kind not in LATHES[:2] or re.search(r"\b(?:вертикальн\w*|деревообрабатывающ\w*)",text):
            missing.append(ask(LATHE, LATHES))
        if (kind == LATHES[0] and "с чпу" in text) or (kind == LATHES[1] and "без чпу" in text):
            missing.append(ask(LATHE,LATHES))
        code = "8458190000" if kind == LATHES[0] else "8458112000"
    return (set(), missing) if missing else ({code}, [])


def industrial_questions(description, questions):
    extra = bearing_questions(description)
    if extra:
        questions = [q for q in questions if q["question"] not in (PURPOSE, BALL)] + extra
    for q in questions:
        if q["question"] == "Какого подтипа роликовый подшипник?" and any(a["question"] == HOUSING_QUESTION for a in questions):
            q["also_if"] = {"question": HOUSING_QUESTION, "answer": HOUSING_OPTIONS[1]}
    if any(q["question"] == PURPOSE for q in questions):
        for use, code in ((AUTO, "8482101001"), (AIR, "8482101002")):
            questions.append({"question": document_question(5, code),
                              "options": [CONFIRMED, ABSENT, "Не знаю"],
                              "show_if": {"question": PURPOSE, "answer": use}})
    return questions
