import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .categorical_rules import normalize
from .compound_rules import compound_decision
from .industrial_rules import industrial_decision



@dataclass(frozen=True)
class Choice:
    prompt: str
    alternatives: tuple


def collect(text, answers, feature):
    states = set()
    for value, _, pattern in feature.alternatives:
        if not pattern:
            continue
        for match in re.finditer(pattern, text):
            before = text[max(0, match.start() - 12):match.start()]
            if not re.search(r"\bне\s*$", before):
                states.add(value)
    for row in answers or []:
        if isinstance(row, dict) and row.get("question") == feature.prompt:
            answer = row.get("answer")
            if isinstance(answer, str) and answer:
                states.add(answer)
    if len(states) != 1:
        return None
    value = states.pop()
    return next((codes for option, codes, _ in feature.alternatives if option == value), None)


def ask(feature):
    return {"question": feature.prompt, "options": [value for value, _, _ in feature.alternatives] + ["Не знаю"]}


AIR_CONDITIONER = Choice("Как представлен кондиционер?", (
    ("Моноблок в едином корпусе", {"8415101000"}, r"\b(?:моноблок|в едином корпусе)\b"),
    ("Сплит-система, оба блока вместе", {"8415109000"}, r"\b(?:сплит[- ]система|сплит[- ]системы)\b.*\b(?:оба блока|внутренний и наружный блок|комплект из двух блоков)\b"),
    ("Только отдельный внутренний или наружный блок бытовой системы", {"8415900009"}, r"\b(?:только|отдельно)\s+(?:внутренний|наружный) блок\b"),
))
WATER_HEATER = Choice("Какой тип электрического водонагревателя?", (
    ("Проточный", {"8516101100"}, r"\bпроточн\w*\b"),
    ("Накопительный или погружной", {"8516108000"}, r"\b(?:накопительн\w*|погружн\w*)\b"),
))
HANDBAG = Choice("Из чего выполнена лицевая поверхность сумки?", (
    ("Натуральная или композиционная кожа", {"4202210000"}, r"\bлицев\w* поверхност\w* (?:из )?(?:натуральн\w*|композиционн\w*) кож\w*\b"),
    ("Листы пластмассы", {"4202221000"}, r"\bлицев\w* поверхност\w* из листов пластмасс\w*\b"),
    ("Текстиль", {"4202229000"}, r"\bлицев\w* поверхност\w* из текстил\w*\b"),
    ("Другой материал", {"4202290000"}, r"\bлицев\w* поверхност\w* из прочих материалов\b"),
))
HAIR = Choice("Из какого материала полностью изготовлен парик?", (
    ("Человеческий волос", {"6704200000"}, r"\b(?:из человеческ\w* волос\w*|100\s*% человеческ\w* волос\w*)\b"),
    ("Синтетический текстильный материал", {"6704110000"}, r"\b(?:из синтетическ\w* (?:волос\w*|волокон|нитей)|100\s*% синтетическ\w* волокон)\b"),
    ("Другой материал", {"6704900000"}, r"\bиз волос\w* животных\b"),
))
SOLE = Choice("Из какого материала изготовлена подошва обуви (без других частей обуви)?", (
    ("Резина", {"6406201000"}, r"\b(?:из резины|резиновая)\b"),
    ("Пластмасса", {"6406209000"}, r"\b(?:из пластмассы|пластмассовая)\b"),
    ("Натуральная или композиционная кожа", {"6406906000"}, r"\bподошв\w* для обуви из (?:натуральн\w*|композиционн\w*) кож\w*\b"),
    ("Другой материал", {"6406909000"}, None),
))
POTATO = Choice("Какое назначение свежего картофеля?", (
    ("Семенной", {"0701100000"}, r"\bсеменн\w*\b"),
    ("Для производства крахмала", {"0701901000"}, r"\bдля производства крахмала\b"),
    ("Пищевой, не для посева или крахмала", {"0701905000", "0701909000"}, r"\b(?:пищев\w*|столов\w*|для употребления в пищу)\b"),
))
YOUNG = Choice("Картофель молодой?", (
    ("Да", {"0701905000"}, r"\bмолод(?:ой|ого|ым)\b"),
    ("Нет", {"0701909000"}, r"\b(?:немолодой|зрелый|старый)\b"),
))
PEAR = Choice("Груши предназначены для производства грушевого сидра и поставляются навалом?", (
    ("Да", {"0808301000"}, r"\bдля производства грушевого сидра\b.*\bнавалом\b"),
    ("Нет", {"0808309000"}, r"\b(?:десертн\w*|столов\w*|в (?:коробках|ящиках))\b"),
))
CABLE = Choice("Волоконно-оптический кабель встроен в металлический грозозащитный трос или фазный провод?", (
    ("Да", {"8544700001"}, r"\bвстроен\w* в (?:металлическ\w* грозозащитн\w* трос|фазн\w* провод)\b"),
    ("Нет", {"8544700009"}, r"\b(?:без грозозащитного троса и фазного провода|не встроен\w* в (?:металлический )?грозозащитный трос или (?:в )?фазный провод)\b"),
))



SHIRT_MATERIAL = Choice("Какой состав основного трикотажного полотна футболки?", (
    ("100% хлопок", {"6109100000"}, r"\b100\s*%\s*хлоп\w*\b|\bхлоп\w*\s*100\s*%"),
    ("100% шерсть или тонкий волос животных", {"6109902000"}, r"\b100\s*%\s*(?:овечь\w*\s+)?шерст\w*\b"),
    ("100% химические нити", {"6109902000"}, r"\b100\s*%\s*химическ\w* нит\w*\b"),
    ("100% лён", {"6109909000"}, r"\b100\s*%\s*(?:лен|льна|льнян\w*)\b"),
    ("Смешанный или иной состав", set(), None),
))



ORGAN_EXTRACT = Choice("Каково происхождение экстракта желез или органов для органотерапии?", (
    ("Человеческое", {"3001201000"}, r"\bчеловеческ\w* происхожд\w*\b"),
    ("Животное", {"3001209000"}, r"\bживотн\w* происхожд\w*\b"),
))


def confirmed_material(description, answers, day, selected):
    # Supply confirmed, narrowly scoped product facts to the general
    # validators when a product-specific choice identified the exact code.
    from .categorical_rules import categorical_conditions
    if not selected or len(selected) != 1 or decision(description, answers, day)[1]:
        return {}
    code = next(iter(selected))
    if code == "8458112000":
        return {"cnc": "С ЧПУ"}
    if code == "0910911000":
        return {"branch:09:недробленые и немолотые": "Да"}
    if code == "1902110000":
        return {"branch:19:содержащие яйца": "Да"}
    condition = categorical_conditions().get(code)
    if condition and condition[0] in {"material", "origin", "dental_packaging"}:
        return {condition[0]: condition[1]}
    return {}



def tshirt_mixture(text):
    if not re.search(r"\b(?:одно полотно|однослойное полотно|основное полотно|смесь в одном полотне)\b", text):
        return None
    if re.search(r"\b(?:подкладк\w*|сло[ий]|отделк\w*|комплект\w*)\b", text):
        return None
    shares = re.findall(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*%\s*(хлоп\w*|химическ\w* нит\w*)\b", text)
    if len(shares) != 2 or len(re.findall(r"\d+(?:[.,]\d+)?\s*%", text)) != 2:
        return None
    values = {("cotton" if name.startswith("хлоп") else "chemical"): Decimal(amount.replace(",", "."))
              for amount, name in shares}
    if len(values) != 2 or sum(values.values()) != 100 or min(values.values()) <= 0:
        return None
    # Where equal, the later relevant textile heading applies under note 2;
    # for cotton vs chemical filaments that is the chemical-filament branch.
    return {"6109100000"} if values["cotton"] > values["chemical"] else {"6109902000"}


def decision(description, answers, day):
    text = normalize(description)
    industrial = industrial_decision(text, answers)
    if industrial is not None:
        return industrial
    compound = compound_decision(text, answers)
    if compound is not None:
        return compound
    # Scope is the product itself, not a component mentioned in its description.
    if re.search(r"\b(?:набор|игрушечн\w*)\b", text):
        return None, []
    exception = note_decision(text, answers)
    if exception is not None:
        return exception
    if re.match(r"^(?:зубная нить|зубной шелк)\b", text):
        from .categorical_rules import categorical_facts, question
        packaged = categorical_facts(description, answers).get("dental_packaging")
        if packaged == "Да":
            return {"3306200000"}, []
        if packaged is None:
            return None, [question("dental_packaging")]
    feature = None
    if re.match(r"^(?:(?:взрослая|мужская|женская)\s+)?футболка\b", text) and re.search(r"\bтрикотаж\w*\b", text) and not re.search(r"\b(?:сло[ий]|подкладк\w*|комплект\w*)\b", text):
        selected = tshirt_mixture(text)
        if not selected and text.count("%") < 2:
            selected = collect(text, answers, SHIRT_MATERIAL)
        if selected:
            return selected, []
        if "%" in text or "смесь" in text or "смешан" in text:
            mixture = Choice("Как соотносятся хлопок и химические нити по массе в единственном полотне без иных компонентов?", (
                ("Хлопка больше", {"6109100000"}, None),
                ("Химических нитей больше или поровну", {"6109902000"}, None),
                ("Есть другие компоненты или несколько полотен", set(), None),
            ))
            result = collect("", answers, mixture)
            return (result, []) if result else (None, [ask(mixture)])
        # A mixed/unspecified fabric requires its own legal composition
        # assessment; preserve the existing garment selection here.
        return None, []
    if re.match(r"^кондиционер\b", text) and re.search(r"\b(?:волос\w*|белья|тканей|ополаскиватель)\b", text):
        return None, []
    if re.match(r"^(?:настенн\w* |оконн\w* |потолочн\w* |напольн\w* )?кондиционер\b", text) and not re.search(
        r"\b(?:мобильн\w*|централизованн\w*|для автомобиля|для воздушных судов|автомобильн\w*|промышленн\w*|канальн\w*)\b", text
    ):
        feature = AIR_CONDITIONER
    elif re.match(r"^экстракт\w* (?:желез|органов)\b", text) and re.search(r"\bдля органотерапии\b", text):
        feature = ORGAN_EXTRACT
    elif re.match(r"^электрическ\w* водонагреватель\b", text):
        feature = WATER_HEATER
    elif re.match(r"^сумка (?:дамская|женская)\b|^(?:дамская|женская) сумка\b", text) and not re.search(r"\b(?:спортивн\w*|дорожн\w*|рюкзак\w*)\b", text):
        feature = HANDBAG
    elif re.match(r"^парик\b", text) and not re.search(r"\b(?:детал\w*|част[ьи]|накладк\w*|смешан\w*)\b", text):
        feature = HAIR
    elif re.match(r"^подошв\w* для обуви\b", text) and not re.search(r"\b(?:верх\w*|стельк\w*)\b", text):
        feature = SOLE
    elif re.match(r"^(?:свежий|охлажденный) картофель\b", text):
        feature = POTATO
    elif re.match(r"^свежие груши\b", text) and day.month >= 8:
        feature = PEAR
    elif re.match(r"^(?:волоконно[- ]оптический|оптоволоконный) кабель\b", text) and day >= date(2026, 12, 27):
        feature = CABLE
    if feature:
        if re.search(r"\b(?:смесь|комбинированн\w*)\b", text):
            return None, []
        selected = collect(text, answers, feature)
        if selected is None:
            choices = set().union(*(codes for _, codes, _ in feature.alternatives))
            return choices, [ask(feature)]
        if feature == POTATO and "0701905000" in selected and day.month <= 6:
            young = collect(text, answers, YOUNG)
            return (young or selected), ([] if young else [ask(YOUNG)])
        return selected, []
    return None, []


def merge_required(required, questions):
    titles = {q["question"] for q in required}
    redundant = []
    if HANDBAG.prompt in titles:
        redundant.append(r"лицев\w* поверхност|из какого материала изготовлена (?:дамская |женская )?сумка")
    if AIR_CONDITIONER.prompt in titles:
        redundant.append(r"сплит[- ]систем.*(?:корпус|моноблок)|как представлен кондиционер")
    result = list(required)
    for row in questions or []:
        if not isinstance(row, dict) or not isinstance(row.get("question"), str):
            continue
        title = row["question"]
        if title in titles or any(re.search(expr, normalize(title)) for expr in redundant):
            continue
        result.append(row)
        titles.add(title)
    return result


# Exact descriptions only. A kit, processed preparation or component needs
# separate assessment. Keys refer to the source group in tnved_notes.json.
NOTE_ROUTES = (
    ("22", r"(?:морская вода|вода морская)(?: природная| без добавок)?", "2501001000"),
    ("25", r"(?:мелки?|мелок) для бильярда", "9504200009"),
    ("28", r"(?:графит искусственный|искусственный графит)", "3801100000"),
    ("35", r"(?:сухие активные пекарные дрожжи|дрожжи пекарные активные сухие)", "2102103100"),
    ("44", r"(?:активированный древесный уголь|древесный уголь активированный)", "3802100000"),
    ("95", r"(?:праздничные |новогодние )?(?:восковые |парафиновые )?свечи(?: для торта)?", "3406000000"),
)
MALT = Choice("Какое содержание сухого экстракта в солодовом экстракте по массе?", (
    ("Не менее 90%", {"1901901100"}, None),
    ("Менее 90%", {"1901901900"}, None),
))
VACUUM = Choice("У пылесоса есть встроенный электродвигатель?", (
    ("Да", {"8508110000", "8508190001", "8508190009"}, r"\bсо встроенным электродвигателем\b"),
    ("Нет", {"8508600000"}, r"\bбез встроенного электродвигателя\b"),
))
POWER = Choice("Какова мощность пылесоса?", (
    ("До 1500 Вт включительно", {"low"}, None),
    ("Более 1500 и не более 2000 Вт", {"middle"}, None),
    ("Более 2000 Вт", {"high"}, None),
))
VOLUME = Choice("Каков объём пылесборника пылесоса?", (
    ("До 20 л включительно", {"low"}, None),
    ("Более 20 и не более 30 л", {"middle"}, None),
    ("Более 30 л", {"high"}, None),
))


def band(text, answers, feature, pattern, bounds):
    matches = re.findall(pattern, text)
    selected = collect("", answers, feature)
    if not matches:
        return selected
    if len(matches) != 1:
        return None
    value = Decimal(matches[0].replace(",", "."))
    if value <= 0:
        return None
    result = {"low" if value <= bounds[0] else "middle" if value <= bounds[1] else "high"}
    if any(isinstance(a, dict) and a.get("question") == feature.prompt for a in answers or []) and selected != result:
        return None
    return result


def note_decision(text, answers):
    text = text.rstrip(". ")
    if re.fullmatch(r"(?:рис длиннозерный|длиннозерный рис)(?:,? (?:пропаренный|непропаренный|полностью обрушенный|полуобрушенный|шелушеный|нешелушеный))*", text):
        return rice_decision(text, answers)
    if re.fullmatch(r"(?:зонт(?: складной| дождевой| садовый)?|складной зонт|садовый зонт)", text):
        result = collect(text, answers, UMBRELLA)
        return (result, []) if result else (set(), [ask(UMBRELLA)])
    if re.fullmatch(r"(?:макаронные изделия|макароны) без начинки", text):
        result = collect(text, answers, PASTA)
        return (result, []) if result else (set(), [ask(PASTA)])
    for _, pattern, code in NOTE_ROUTES:
        if re.fullmatch(pattern, text):
            return {code}, []
    # Group 13, note 1: plain malt extract belongs to heading 1901.
    if re.fullmatch(r"(?:солодовый экстракт|экстракт солодовый)(?:,? (?:содержание )?сухого экстракта[: ]+[\d]+(?:[.,]\d+)?\s*%)?", text):
        result = collect("", answers, MALT)
        pct = re.search(r"(\d+(?:[.,]\d+)?)\s*%", text)
        if pct:
            value = Decimal(pct[1].replace(",", "."))
            measured = {"1901901100" if value >= 90 else "1901901900"}
            if value > 100 or (result and result != measured):
                return None, [ask(MALT)]
            result = measured
        return (result, []) if result else ({"1901901100", "1901901900"}, [ask(MALT)])
    # Group 84, note 1(d in Russian: д): vacuum cleaners belong to 8508.
    if not re.match(r"^(?:бытовой )?пылесос\b", text) or re.search(
        r"\b(?:игрушечн\w*|запчаст\w*|часть|комплект\w*|набор|насадк\w*|аксессуар\w*)\b", text
    ):
        return None
    drive = collect(text, answers, VACUUM)
    if drive == {"8508600000"}:
        return drive, []
    power = band(text, answers, POWER, r"\bмощность(?:ю)?\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*вт\b", (1500, 2000))
    volume = band(text, answers, VOLUME, r"\b(?:объем пылесборника|пылесборник(?:ом)?(?: объемом)?)\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*л\b", (20, 30))
    missing = [] if drive else [ask(VACUUM)]
    if {"high"} in (power, volume):
        return {"8508190009"}, missing
    missing += [ask(f) for value, f in ((power, POWER), (volume, VOLUME)) if not value]
    if missing:
        return drive or {"8508110000", "8508190001", "8508190009", "8508600000"}, missing
    return {"8508110000" if power == volume == {"low"} else "8508190001"}, []


UMBRELLA = Choice("Какой это зонт по конструкции и покрытию?", (
    ("Садовый или аналогичный", {"6601100000"}, r"\bсадовый\b"),
    ("Не садовый, с раздвижным стержнем", {"6601910000"}, None),
    ("Не садовый, с цельным стержнем и тканым покрытием", {"6601992000"}, None),
    ("Не садовый, с цельным стержнем и другим покрытием", {"6601999000"}, None),
))
PASTA = Choice("Как приготовлены макаронные изделия без начинки?", (
    ("Не приготовлены, содержат яйца", {"1902110000"}, None),
    ("Не приготовлены, без яиц и муки из мягкой пшеницы", {"1902191000"}, None),
    ("Не приготовлены, без яиц, с мукой из мягкой пшеницы", {"1902199000"}, None),
    ("Приготовлены, затем высушены", {"1902301000"}, None),
    ("Приготовлены, не высушены", {"1902309000"}, None),
))
RICE_STAGE = Choice("Как обработан длиннозёрный рис (длина зерна более 6 мм)?", (
    ("Рис-сырец для посева", {"seed"}, None),
    ("Нешелушёный, не для посева", {"raw"}, None),
    ("Шелушёный неполированный", {"brown"}, r"\bшелушеный\b"),
    ("Полуобрушенный", {"semi"}, r"\bполуобрушенный\b"),
    ("Полностью обрушенный", {"white"}, r"\bполностью обрушенный\b"),
))
RICE_RATIO = Choice("Каково отношение длины зерна риса к ширине?", (
    ("Более 2, но менее 3", {"narrow"}, None),
    ("3 или более", {"wide"}, None),
    ("2 или менее", set(), None),
))
RICE_LICENSE = Choice("На поставку риса распространяется квота по международному договору ЕАЭС и имеется лицензия компетентного органа?", (
    ("Да, оба условия выполнены", {"licensed"}, None),
    ("Нет, хотя бы одно условие не выполнено", {"regular"}, None),
))
RICE_CODES = {
    # steamed ratio < 3, steamed >= 3, ordinary < 3, ordinary >= 3
    "raw": ("1006102500", "1006102700", "1006109600", "1006109800"),
    "brown": ("1006201500", "1006201700", "1006209600", "1006209800"),
    "semi": ("1006302500", "1006302700", "1006304600", "1006304800"),
    "white": ("1006306500", "100630670", "1006309600", "100630980"),
}


def rice_decision(text, answers):
    from .categorical_rules import categorical_facts, question
    stage = collect(text, answers, RICE_STAGE)
    if stage == {"seed"} and re.search(r"\b(?:пропаренный|шелушеный|полуобрушенный|полностью обрушенный)\b", text):
        return set(), [ask(RICE_STAGE)]
    if stage == {"seed"}:
        return {"1006101000"}, []
    ratio = collect(text, answers, RICE_RATIO)
    key = "branch:10:пропаренный"
    steamed = categorical_facts(text, answers).get(key)
    if (steamed == "Нет" and "пропаренный" in text.split()) or (steamed == "Да" and "непропаренный" in text.split()):
        return set(), [question(key)]
    missing = [] if stage else [ask(RICE_STAGE)]
    if not steamed:
        missing.append(question(key))
    if not ratio:
        missing.append(ask(RICE_RATIO))
    if missing:
        if (not stage or stage == {"white"}) and (not ratio or ratio == {"wide"}):
            missing.append(ask(RICE_LICENSE))
        return set(), missing
    code = RICE_CODES[next(iter(stage))][2 * (steamed == "Нет") + (ratio == {"wide"})]
    if len(code) == 9:
        status = collect("", answers, RICE_LICENSE)
        if not status:
            return {code+"1", code+"9"}, [ask(RICE_LICENSE)]
        code += "1" if status == {"licensed"} else "9"
    return {code}, []
