"""Conservative, explicit conditions derived from mutually exclusive tariff labels."""
import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from .branch_rules import BRANCHES, OPPOSITES
from .catalog import catalog_periods
from .seasonal import in_season
from .quantitative_rules import LABELS, normalize


@dataclass(frozen=True)
class Feature:
    question: str
    labels: dict
    evidence: dict


# Each value is tied to an exact leaf label. Words in the name of a
# parent heading often describe several alternatives, so never use them
# as unconditional requirements.
FEATURES = {
    "condition": Feature("Товар новый или бывший в употреблении?", {
        "Новый": ("новые", "новый", "новая", "новое"),
        "Бывший в употреблении": ("бывшие в употреблении", "бывший в употреблении", "бывшая в употреблении"),
    }, {"Новый": r"\bнов(?:ый|ая|ые|ое)\b", "Бывший в употреблении": r"\b(?:бывш\w* в употреблении|б/у)\b"}),
    "glazing": Feature("Изделие глазурованное?", {
        "Глазурованное": ("глазурованные", "глазурованная", "глазурованные изделия"),
        "Неглазурованное": ("неглазурованные", "неглазурованная", "неглазурованные изделия"),
    }, {"Глазурованное": r"\bглазурован\w*\b", "Неглазурованное": r"\b(?:неглазурован\w*|без глазури)\b"}),
    "shell": Feature("Продукт в скорлупе или без скорлупы?", {
        "В скорлупе": ("в скорлупе",), "Без скорлупы": ("без скорлупы", "очищенные от скорлупы"),
    }, {"В скорлупе": r"\bв скорлупе\b", "Без скорлупы": r"\b(?:без скорлупы|очищенн\w* от скорлупы)\b"}),
    "bone": Feature("Мясо на кости или обваленное?", {
        "На кости": ("на кости", "с костями"), "Обваленное": ("обваленное", "мясо обваленное", "мясо без костей"),
    }, {"На кости": r"\b(?:на кости|с костями)\b", "Обваленное": r"\b(?:обваленн\w*|без костей)\b"}),
    "frozen": Feature("Продукт свежий или замороженный?", {
        "Свежий или охлаждённый": ("свежие или охлажденные", "свежая или охлажденная", "свежие", "свежая"),
        "Замороженный": ("замороженные", "замороженная", "замороженное", "замороженный"),
    }, {"Свежий или охлаждённый": r"\b(?:свеж\w*|охлажден\w*)\b", "Замороженный": r"\bзаморожен\w*\b"}),
    "textile_finish": Feature("Как выполнена отделка ткани?", {
        "Неотбелённая или отбелённая": ("неотбеленные или отбеленные", "неотбеленная или отбеленная"),
        "Окрашенная": ("окрашенные", "окрашенная"),
        "Напечатанная": ("напечатанные", "напечатанная"),
        "Из пряжи разных цветов": ("из пряжи различных цветов", "из нитей различных цветов"),
    }, {"Неотбелённая или отбелённая": r"\b(?:неотбелен\w*|отбелен\w*)\b",
        "Окрашенная": r"\bокрашенн\w*\b", "Напечатанная": r"\bнапечатан\w*\b",
        "Из пряжи разных цветов": r"\bиз (?:пряжи|нитей) (?:разных|различных) цветов\b"}),
    "cnc": Feature("У станка есть числовое программное управление?", {
        "С ЧПУ": ("с числовым программным управлением",), "Без ЧПУ": ("без числового программного управления",),
    }, {"С ЧПУ": r"\b(?:с чпу|с числовым программным управлением)\b",
        "Без ЧПУ": r"\b(?:без чпу|без числового программного управления)\b"}),
    "power_source": Feature("Привод изделия электрический?", {
        "Электрический": ("приводимые в действие электричеством", "с электрическим приводом"),
        "Другой привод": ("не приводимые в действие электричеством", "без электрического привода"),
    }, {"Электрический": r"\b(?:электрическ\w* привод\w*|привод электрическ\w*)\b",
        "Другой привод": r"\b(?:без электрического привода|ручной привод)\b"}),
    "sex": Feature("Для какой категории предназначено изделие?", {
        "Мужское": ("мужская", "мужские", "для мужчин или мальчиков"),
        "Женское": ("женская", "женские", "для женщин или девочек"),
        "Не идентифицируется как мужское или женское": ("обувь, которая не может быть идентифицирована как мужская или женская обувь",),
    }, {"Мужское": r"\bмужск\w*\b", "Женское": r"\bженск\w*\b",
        "Не идентифицируется как мужское или женское": r"\bунисекс\b"}),
    "origin": Feature("Каково биологическое происхождение данного вещества?", {
        "Человеческое": ("человеческого происхождения",),
        "Животное": ("животного происхождения",),
        "Растительное": ("растительного происхождения",),
        "Микробиологическое": ("микробиологического происхождения",),
    }, {"Человеческое": r"\bчеловеческ\w* происхожд\w*\b",
        "Животное": r"\bживотн\w* происхожд\w*\b",
        "Растительное": r"\bрастительн\w* происхожд\w*\b",
        "Микробиологическое": r"\bмикробиологическ\w* происхожд\w*\b"}),
    "wine_origin": Feature("Какой защищённый статус происхождения вина подтверждён документами?", {
        "PDO": ("с защищенным наименованием по происхождению (Protected Designation of Origin, PDO)",),
        "PGI": ("с защищенным географическим указанием (Protected Geographical Indication, PGI)",),
    }, {"PDO": r"\bподтвержден\w*\s+(?:статус\s+)?pdo\b",
        "PGI": r"\bподтвержден\w*\s+(?:статус\s+)?pgi\b",
        "Без защищённого статуса": r"\bбез защищенного статуса происхождения\b"}),
    "material": Feature("Из какого единственного материала изготовлен определяющий классификацию элемент?", {
        "Резина": ("из резины",),
        "Пластмасса": ("из пластмассы", "пластмассовые"),
        "Алюминий": ("из алюминия",),
        "Нержавеющая сталь": ("из коррозионностойкой стали",),
        "Инструментальная сталь": ("из инструментальной стали",),
        "Быстрорежущая сталь": ("из быстрорежущей стали",),
        "Древесина": ("из древесины", "деревянные"),
        "Бамбук": ("из бамбука",),
        "Ротанг": ("из ротанга",),
        "Полипропилен": ("из полипропилена", "полипропиленовые"),
        "Человеческий волос": ("из человеческого волоса",),
    }, {"Резина": r"\bматериал(?: изделия)?\s*[:=]\s*100\s*%\s*резин\w*\b",
        "Пластмасса": r"\bматериал(?: изделия)?\s*[:=]\s*100\s*%\s*пластмасс\w*\b",
        "Алюминий": r"\bматериал(?: изделия)?\s*[:=]\s*100\s*%\s*алюмини\w*\b",
        "Нержавеющая сталь": r"\bматериал(?: изделия)?\s*[:=]\s*коррозионностойк\w* стал\w*\b",
        "Инструментальная сталь": r"\bматериал(?: изделия)?\s*[:=]\s*инструментальн\w* стал\w*\b",
        "Быстрорежущая сталь": r"\bматериал(?: изделия)?\s*[:=]\s*быстрорежущ\w* стал\w*\b",
        "Древесина": r"\bматериал(?: изделия)?\s*[:=]\s*100\s*%\s*древесин\w*\b",
        "Бамбук": r"\bматериал(?: изделия)?\s*[:=]\s*100\s*%\s*бамбук\w*\b",
        "Ротанг": r"\bматериал(?: изделия)?\s*[:=]\s*100\s*%\s*ротанг\w*\b",
        "Полипропилен": r"\bматериал(?: изделия)?\s*[:=]\s*100\s*%\s*полипропилен\w*\b",
        "Человеческий волос": r"\bматериал(?: изделия)?\s*[:=]\s*100\s*%\s*человеческ\w* волос\w*\b",
        "Иной материал": r"(?!)"}),
    "dental_packaging": Feature("Зубная нить расфасована отдельно для розничной продажи?", {
        "Да": ("нити, используемые для очистки межзубных промежутков (зубной шелк)",),
    }, {"Да": r"\b(?:индивидуальн\w* упаков\w* для розничн\w* продаж\w*|расфасован\w* для розничн\w* продаж\w*)\b",
        "Нет": r"\b(?:без розничной упаковки|не расфасован\w* для розничной продажи)\b"}),
}

BRANCH_INDEX = {}
for group, label, title in BRANCHES:
    key = f"branch:{group}:{label}"
    FEATURES[key] = Feature(title, {}, {"Да": None, "Нет": None})
    BRANCH_INDEX[group, label] = (key, "Да")
for (group, label), positive in OPPOSITES.items():
    BRANCH_INDEX[group, label] = (BRANCH_INDEX[group, positive][0], "Нет")


def branch_level(code, level):
    # Some source rows include an editorial start date in the level title.
    label = re.sub(r": \(с \d{2}\.\d{2}\.\d{4}\)$", "", normalize(level))
    return BRANCH_INDEX.get((code[:2], label))


# Exact leaves require a defined quality. Only enable attributes where
# wording is a directly recognisable tariff condition, not a marketing label.
@lru_cache(maxsize=1)
def labels_inventory():
    with LABELS.open(encoding="utf-8", newline="") as stream:
        return {row["code"]: row for row in csv.DictReader(stream)}


@lru_cache(maxsize=1)
def categorical_conditions():
    by_label = {normalize(label): (key, value)
                for key, feature in FEATURES.items()
                for value, labels in feature.labels.items() for label in labels}
    result = {}
    for code, row in labels_inventory().items():
        condition = branch_level(code, row["leaf_name"]) or by_label.get(normalize(row["leaf_name"]))
        if condition:
            result[code] = condition
    return result


@lru_cache(maxsize=1)
def categorical_residuals():
    families = defaultdict(list)
    for code, row in labels_inventory().items():
        parent, sep, leaf = row["full_name"].rpartition(" → ")
        if sep and normalize(leaf) == normalize(row["leaf_name"]):
            families[code[:6], normalize(parent)].append(code)
    conditions = categorical_conditions()
    result = {}
    for family in families.values():
        if len(family) != 2:
            continue
        specific = [code for code in family if code in conditions]
        residual = [code for code in family if normalize(labels_inventory()[code]["leaf_name"]) in {"прочие", "прочий", "прочая", "прочее"}]
        if len(specific) == len(residual) == 1:
            result[residual[0]] = specific[0]
    return result


def active(code, day):
    return in_season(code, day) and any(start <= day and (end is None or day <= end)
                                      for start, end in catalog_periods().get(code, ()))


def categorical_facts(description, answers):
    text = normalize(description)
    facts = {}
    for key, feature in FEATURES.items():
        evidence = set()
        for value, pattern in feature.evidence.items():
            if pattern is None:
                continue
            for match in re.finditer(pattern, text):
                before = text[max(0, match.start() - 24):match.start()]
                if not re.search(r"\b(?:не|без)\s*$", before):
                    evidence.add(value)
        for answer in answers or []:
            if isinstance(answer, dict) and answer.get("question") == feature.question:
                value = answer.get("answer")
                if isinstance(value, str) and value in feature.evidence:
                    evidence.add(value)
        if len(evidence) == 1:
            facts[key] = evidence.pop()
    if re.match(r"^(?:рис длиннозерный|длиннозерный рис)\b", text):
        key = "branch:10:пропаренный"
        if not any(isinstance(a, dict) and a.get("question") == FEATURES[key].question for a in answers or []):
            evidence = set(re.findall(r"\b(?:не)?пропаренный\b", text))
            if len(evidence) == 1:
                facts[key] = "Да" if "пропаренный" in evidence else "Нет"
    for row in answers or []:
        if not isinstance(row, dict):
            continue
        if row.get("question") == "Какой это зонт по конструкции и покрытию?" and row.get("answer") == "Не садовый, с раздвижным стержнем":
            facts.setdefault("branch:66:имеющие раздвижной стержень", "Да")
        if row.get("question") == "Как приготовлены макаронные изделия без начинки?" and row.get("answer") == "Не приготовлены, содержат яйца":
            facts.setdefault("branch:19:содержащие яйца", "Да")
    if re.fullmatch(r"(?:живая )?чистопородная племенная лошадь[.]?", text):
        facts.setdefault("branch:01:чистопородные племенные животные", "Да")
    if re.fullmatch(r"(?:сухие активные пекарные дрожжи|дрожжи пекарные активные сухие)[.]?", text):
        facts.setdefault("branch:21:дрожжи активные", "Да")
    return facts


@lru_cache(maxsize=1)
def inherited_conditions():
    """Only entire unambiguous parent levels. Never infer from a substring."""
    lookup = {normalize(label): (key, value) for key, feature in FEATURES.items()
              for value, labels in feature.labels.items() for label in labels}
    result = {}
    for code, row in labels_inventory().items():
        parents = normalize(row["full_name"]).split(" → ")[:-1]
        conditions = [lookup[level] for level in parents if level in lookup
                      and level not in {"свежая", "свежие"}]
        conditions.extend(item for level in parents if (item := branch_level(code, level)))
        if conditions:
            result[code] = tuple(dict.fromkeys(conditions))
    return result


def requirements(code, day):
    for key, value in inherited_conditions().get(code, ()):
        yield key, value, False
    if code in categorical_conditions():
        yield *categorical_conditions()[code], False
    other = categorical_residuals().get(code)
    if other and active(other, day):
        yield *categorical_conditions()[other], True


def evaluate_categories(code, facts, day):
    missing = []
    for key, value, residual in requirements(code, day):
        fact = facts.get(key)
        if fact is None or (key == "material" and value == "Полипропилен" and fact == "Пластмасса"):
            missing.append(key)
            continue
        matches = fact == value or (key == "material" and value == "Пластмасса" and fact == "Полипропилен")
        if matches == residual:
            return FEATURES[key].question, []
    return None, missing


def categorical_status(code, facts, day):
    conflict, missing = evaluate_categories(code, facts, day)
    return conflict, next(iter(missing), None)


def question(key):
    feature = FEATURES[key]
    return {"question": feature.question, "options": [*feature.evidence, "Не знаю"]}


def categorical_questions(choices, facts, day):
    if not choices:
        return []
    heading = choices[0]["code"][:4]
    codes = [row["code"] for row in choices if row["code"].startswith(heading)]
    missing = [set(evaluate_categories(code, facts, day)[1]) for code in codes]
    common = set.intersection(*missing)
    return [question(key) for key in FEATURES if key in common]
