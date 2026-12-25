"""Narrow rules based on EEC notes 09/1, 16/2, 19/1, 30/1 and headings 8206, 8214."""
import re
from decimal import Decimal

from .quantitative_rules import normalize


YES = "Да"
NO = "Нет"
UNKNOWN = "Не знаю"
RETAIL = "Набор продаётся конечному покупателю в общей упаковке без переупаковки?"
TOOLS = "Основу набора составляют ручные инструменты из разных категорий (например, ключи и плоскогубцы), остальные принадлежности второстепенны?"
NAILS = "Это комплект инструментов для маникюра или педикюра без косметических средств и электроприборов?"
FIRST_AID = "Это укомплектованный набор первой помощи с перевязочными материалами, а не пустой футляр?"
COMMON = "Компоненты предназначены для совместного выполнения одной конкретной задачи?"
PASTA_SET = "Основа розничного набора — сырые спагетти без начинки, дополнения — только тёртый сыр и томатный соус?"
PASTA_KIND = "Каков состав самих спагетти?"
KINDS = ("С яйцами", "Без яиц и муки из мягкой пшеницы", "Без яиц, с мукой из мягкой пшеницы")
SPICE = "Смесь состоит только из пряностей, без соли, сахара, ароматизаторов и других добавок?"
GRIND = "Пряности в смеси дроблёные или молотые?"
FISH = "В готовом изделии более 20% по массе рыбы, ракообразных, моллюсков и других водных беспозвоночных суммарно?"
MEAT = "Доля мясных компонентов с учётом жиров превышает 20% массы всего изделия?"
COOKED = "Изделия с начинкой уже подвергались тепловой обработке?"
SOUP = "Это готовый суп, бульон или заготовка для супа, а не отдельная лапша с приправой?"
LENSES = "Каково назначение средства для контактных линз?"
LENS_OPTIONS = ("Раствор для хранения линз", "Капли для контактных линз", "Другое")
SPICE_GROUPS = {
    "0904": r"(?:черный перец|белый перец|перец черный|перец белый|паприка)",
    "0905": "ваниль", "0906": "корица", "0907": "гвоздика",
    "0908": "(?:мускатный орех|кардамон)", "0909": "(?:кориандр|тмин|фенхель|анис)",
    "0910": "(?:имбирь|куркума|тимьян|лавровый лист)",
}


def response(answers, prompt, options=(YES, NO)):
    values = [a.get("answer") for a in answers or [] if isinstance(a, dict) and a.get("question") == prompt]
    if values and values[0] in options and all(v == values[0] for v in values):
        return values[0]
    return None


def ask(prompt, options=(YES, NO)):
    return {"question": prompt, "options": [*options, UNKNOWN]}


def require(answers, prompts, code):
    if any(response(answers, p) == NO for p in prompts):
        return set(), [notice("Условия специальной позиции не выполнены. Уточните назначение, комплектность и способ поставки.")]
    missing = [ask(p) for p in prompts if response(answers, p) != YES]
    return (set(), missing) if missing else ({code}, [])


def notice(message):
    return {"question": message, "options": ["Требуется уточнение"]}


def kit(text, answers):
    if re.search(r"\b(?:игрушечн\w*|детск\w* для игр|муляж\w*)\b", text):
        return None
    if "спагетти" in text and "сыр" in text and "томат" in text:
        missing = [ask(p) for p in (RETAIL, COMMON, PASTA_SET) if response(answers, p) != YES]
        kind = response(answers, PASTA_KIND, KINDS)
        if not kind:
            missing.append(ask(PASTA_KIND, KINDS))
        if missing:
            return set(), missing
        return {("1902110000", "1902191000", "1902199000")[KINDS.index(kind)]}, []
    if re.search(r"\b(?:маникюрн\w*|педикюрн\w*|для (?:маникюра|педикюра))\b", text):
        if not re.search(r"\b(?:лак|крем|лампа|электрическ\w*)\b", text):
            return require(answers, [NAILS], "8214200000")
    if "первой помощи" in text or text.startswith("аптечка"):
        if not re.search(r"\b(?:пуст\w*|без содержимого|без наполнения)\b", text):
            return require(answers, [FIRST_AID], "3006500000")
    if re.search(r"\b(?:инструмент\w*|отвертк\w*|плоскогубц\w*|гаечн\w*)\b", text):
        groups = [r"пила|ножовка", r"плоскогубцы|кусачки|пассатижи|напильник\w*",
                  r"ключ(?:и|ей)?|трещотк\w*|торцев\w* голов\w*", r"отвертк\w*|молоток|молотки|стамеск\w*"]
        if sum(bool(re.search(r"\b(?:" + pat + r")\b", text)) for pat in groups) >= 2 and not re.search(
            r"\b(?:электроинструмент\w*|аккумуляторн\w*|дрель|электрическ\w*|только|без|не)\b", text
        ):
            return require(answers, [RETAIL, TOOLS], "8206000000")
    # OPI 3(b) is not sufficient by itself to assign a tariff code.
    return None


def spices(text, answers):
    groups = {k for k, pattern in SPICE_GROUPS.items() if re.search(r"\b" + pattern + r"\b", text)}
    if re.search(r"\b(?:соль|соли|сахар|ароматизатор\w*|усилитель|крахмал)\b", text.replace("без соли", "")):
        return set(), [notice("Уточните доли добавок и назначение смеси. Требуется отличить пряности от готовой приправы.")]
    if re.match(r"^смесь (?:специй|пряностей) карри\b", text):
        return require(answers, [SPICE], "0910910500")
    pepper = re.fullmatch(r"смесь (?:перцев|пряностей|специй)[: ]+(?:черный перец, белый перец|белый перец, черный перец)\.?", text)
    # Only use known ingredients. An unidentified mixture cannot be assigned
    # to 0910 by counting words or items.
    if len(groups) < 2 and not pepper:
        return set(), [notice("Уточните в описании полный перечень пряностей и их ботанический вид.")]
    ground = response(answers, GRIND)
    missing = [] if response(answers, SPICE) == YES else [ask(SPICE)]
    if not ground or (ground == NO and re.search(r"\bмолот\w*", text)) or (ground == YES and "целых" in text):
        missing.append(ask(GRIND))
    if missing:
        return set(), missing
    if pepper:
        return ({"0904120000"} if ground == YES else {"0904110000"}), []
    return ({"0910919000"} if ground == YES else {"0910911000"}), []


def mass_groups(text):
    """Only explicit percentages of the finished product, never filling percentages."""
    m = re.search(r"состав (?:всего|готового) изделия\s*:\s*([^;\n]+)$", text)
    if not m:
        return None
    fish = meat = total = Decimal(0)
    for part in re.split(r",\s*(?=[а-я])", m[1].rstrip(".")):
        item = re.fullmatch(r"([а-я ]+?)\s+(\d+(?:[.,]\d+)?)\s*%", part.strip())
        if not item:
            return None
        weight = Decimal(item[2].replace(",", "."))
        total += weight
        if item[1] in {"рыба", "лосось", "треска", "креветки", "мидии", "кальмар"}:
            fish += weight
        elif item[1] in {"мясо", "свинина", "говядина", "мясо курицы", "колбаса", "жир"}:
            meat += weight
        elif item[1] not in {"мука", "вода", "соль", "лук", "яйца", "картофель", "сыр"}:
            return None
    if total != 100:
        return "invalid"
    return tuple(YES if v > 20 else NO for v in (fish, meat))


def compound_decision(text, answers):
    text = re.sub(r"^название\s*:\s*", "", normalize(text))
    if re.match(r"^(?:(?:подарочный|маникюрный|педикюрный|дорожный|базовый|розничный|автомобильный) )?(?:набор|комплект|аптечка)\b", text):
        result = kit(text, answers)
        if result is not None:
            return result
        if not re.search(
            r"\b(?:одежд\w*|сплит|постельн\w*|игрушечн\w*)\b", text
        ):
            if response(answers, RETAIL) == NO or response(answers, COMMON) == NO:
                return set(), [notice("Требуется раздельная проверка компонентов. Укажите состав и назначение каждого товара в отдельных запросах.")]
            if all(response(answers, p) == YES for p in (RETAIL, COMMON)):
                return set(), [notice("Нужно определить основной компонент и проверить применимость специальных позиций для этого набора.")]
            return set(), [ask(RETAIL), ask(COMMON)]
    if re.match(r"^(?:смесь (?:молотых |целых )?(?:специй|пряностей|перцев)|пряности смесь)\b", text):
        return spices(text, answers)
    if re.match(r"^(?:консервированный |концентрированный |куриный |готовый )?(?:суп|бульон)\b", text) and not re.search(
        r"\b(?:набор|суп-пюре для детей|гомогенизированн\w*|детского питания|лечебн\w*)\b", text
    ):
        return require(answers, [SOUP], "2104100000")
    if re.match(r"^(?:пельмени|равиоли|вареники|макаронные изделия с начинкой)\b", text):
        fish, meat = response(answers, FISH), response(answers, MEAT)
        missing = [ask(p) for p in (FISH, MEAT) if not response(answers, p)]
        measured = mass_groups(text)
        if measured == "invalid" or (measured and any(a and a != b for a,b in zip((fish, meat), measured))):
            return set(), [notice("Проверьте состав всего изделия. Доли должны давать 100% и совпадать с ответами.")]
        if measured:
            fish, meat = measured
            missing = []
        if fish == meat == YES:
            return set(), [notice("Требуется проверка конкурирующих начинок. Уточните долю каждого компонента относительно массы изделия.")]
        cooked = response(answers, COOKED)
        if YES not in (fish, meat) and not cooked:
            missing.append(ask(COOKED))
        if missing:
            return set(), missing
        if YES in (fish, meat):
            return ({"1902201000"} if fish == YES else {"1902203000"}), []
        return ({"1902209100"} if cooked == YES else {"1902209900"}), []
    if re.match(r"^(?:раствор|капли|средство)\b.*\bконтактных линз\b", text) and not re.search(
        r"\b(?:лекарств\w*|лечебн\w*|антибиотик\w*)\b", text
    ):
        value = response(answers, LENSES, LENS_OPTIONS)
        if value in LENS_OPTIONS[:2]:
            return ({"3307900001"} if value == LENS_OPTIONS[0] else {"3307900002"}), []
        return set(), [ask(LENSES, LENS_OPTIONS)]
    return None
