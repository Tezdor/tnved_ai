import csv
import re
from dataclasses import dataclass
from collections import defaultdict
from decimal import Decimal
from functools import lru_cache
from pathlib import Path


LABELS = Path(__file__).resolve().parents[2] / "data" / "tnved_labels.csv"
NUMBER = r"(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[.,]\d+)?"


@dataclass(frozen=True)
class Feature:
    title: str
    attribute: str
    units: dict
    unit: str

    @property
    def question(self):
        return f"Укажите {self.title} ({self.unit}). Если неизвестно, оставьте поле пустым."


LENGTH = {"мм": "1", "см": "10", "м": "1000", "мкм": "0.001"}
MASS = {"мг": "0.001", "г": "1", "кг": "1000", "т": "1000000"}
VOLUME = {"мл": "0.001", "л": "1"}
FEATURES = {
    "thickness": Feature("толщину изделия", r"толщин(?:а|ой|ою|у|е)", LENGTH, "мм"),
    "width": Feature("ширину изделия", r"ширин(?:а|ой|ою|у|е)", LENGTH, "мм"),
    "length": Feature("длину изделия", r"длин(?:а|ой|ою|у|е)", LENGTH, "мм"),
    "outer_diameter": Feature("наружный диаметр", r"наружн(?:ый|ым|ого|ому)\s+диаметр(?:ом|а|у)?", LENGTH, "мм"),
    "diameter": Feature("диаметр", r"диаметр(?:ом|а|у)?", LENGTH, "мм"),
    "package_mass": Feature("массу нетто одной первичной упаковки", r"(?:в первичных упаковках\s+)?(?:нетто[- ]масс(?:а|ой|у|ы)|масс(?:а|ой|у|ы) нетто (?:одной )?(?:первичной )?упаковки)", MASS, "г"),
    "package_volume": Feature("вместимость одной первичной упаковки", r"(?:в (?:первичных )?упаковках\s+|в таре\s+)?(?:нетто[- ]объем(?:ом|а)?|вместимост(?:ью|ь|и))", VOLUME, "л"),
    "item_mass": Feature("массу одного изделия", r"масс(?:а|ой|у|ы) одного изделия", MASS, "г"),
    "grammage": Feature("поверхностную плотность", r"(?:поверхностн(?:ая|ой|ую) плотност(?:ью|ь|и)|масс(?:а|ой|у|ы) 1 м[²2?])", {"г/м²": "1", "г/м2": "1", "г/м?": "1", "г": "1"}, "г/м²"),
    "animal_mass": Feature("массу одного животного", r"масс(?:а|ой|у|ы)(?: одного животного)?", MASS, "г"),
    "fat": Feature("массовую долю жира", r"(?:с )?(?:содержани(?:е|ем|ю) жира|массов(?:ая|ой|ую) дол(?:я|ей|ю) жира)", {"мас.%": "1", "%": "1"}, "%"),
    "alcohol": Feature("объёмную концентрацию спирта", r"(?:с )?(?:фактическ(?:ая|ой|ую) )?(?:объемн(?:ая|ой|ую) )?концентраци(?:я|ей|ю) спирта", {"об.%": "1", "%": "1"}, "%"),
    "moisture": Feature("влажность", r"влажност(?:ью|ь|и)", {"мас.%": "1", "%": "1"}, "%"),
    "apparent_power": Feature("номинальную выходную мощность", r"номинальн(?:ая|ой|ую) выходн(?:ая|ой|ую) мощност(?:ью|ь|и)", {"ква": "1", "ва": "0.001"}, "кВА"),
    "active_power": Feature("мощность", r"мощност(?:ью|ь|и)", {"квт": "1", "вт": "0.001"}, "кВт"),
    "voltage": Feature("рабочее напряжение", r"(?:на )?(?:рабоч(?:ее|им) )?напряжени(?:е|ем|я)", {"в": "1", "кв": "1000"}, "В"),
    "current": Feature("силу тока", r"(?:на )?сил(?:а|у|ой|ы) ток(?:а)?", {"а": "1", "ма": "0.001"}, "А"),
    "age": Feature("возраст товара", r"возраст(?:ом|а)?", {"лет": "1", "год": "1", "года": "1"}, "лет"),
    "carbon": Feature("массовую долю углерода", r"(?:с )?содержани(?:е|ем|ю) углерода", {"мас.%": "1", "%": "1"}, "%"),
    "nickel": Feature("массовую долю никеля", r"(?:с )?содержани(?:е|ем|ю) никеля", {"мас.%": "1", "%": "1"}, "%"),
    "chromium": Feature("массовую долю хрома", r"(?:с )?содержани(?:е|ем|ю) хрома", {"мас.%": "1", "%": "1"}, "%"),
    "purity": Feature("массовую долю основного вещества", r"чистот(?:а|ой|у)", {"мас.%": "1", "%": "1"}, "%"),
    "linear_density": Feature("линейную плотность", r"линейн(?:ая|ой|ую) плотност(?:ью|ь|и)", {"дтекс": "1", "текс": "10"}, "дтекс"),
}


def normalize(text):
    return re.sub(r"\s+", " ", str(text or "").casefold().replace("ё", "е")).strip()


def unit_pattern(feature):
    return "|".join(re.escape(unit) for unit in sorted(feature.units, key=len, reverse=True))


def decimal_value(value):
    return Decimal(value.replace(" ", "").replace("\u00a0", "").replace(",", "."))


CONVERSIONS = {
    "не более": "<=", "не менее": ">=", "более": ">", "менее": "<", "свыше": ">",
    "или более": ">=", "или менее": "<=",
}


@dataclass(frozen=True)
class Bound:
    feature: str
    operator: str
    value: Decimal

    def accepts(self, value):
        return {
            "<": value < self.value, "<=": value <= self.value,
            ">": value > self.value, ">=": value >= self.value,
        }[self.operator]

    def display(self):
        feature = FEATURES[self.feature]
        return f"{feature.title} {self.operator} {self.value.normalize():f} {feature.unit}"


@lru_cache(maxsize=1)
def constraint_patterns():
    patterns = {}
    for key, feature in FEATURES.items():
        unit = unit_pattern(feature)
        comparison = (
            rf"(?:(?P<before>не более|не менее|более|менее|свыше)\s+(?P<n1>{NUMBER})\s*(?P<u1>{unit})"
            rf"|(?P<n2>{NUMBER})\s*(?P<u2>{unit})\s+(?P<after>или более|или менее))(?![\w/])"
        )
        comparison_regex = re.compile(comparison)
        patterns[key] = (re.compile(rf"^(?:с\s+)?{feature.attribute}(?!\w)\s*[, :]*\s*"), comparison_regex)
    return patterns


def segment_bounds(segment):
    # Only interpret a standalone attribute followed by comparisons. Text with
    # additional alternatives, exclusions or ambiguous qualifiers stays for legal review.
    segment = normalize(segment).strip(" .")
    for key, (attribute, pattern) in constraint_patterns().items():
        prefix = attribute.match(segment)
        if not prefix:
            continue
        rest = segment[prefix.end():]
        result = []
        while rest:
            match = pattern.match(rest)
            if not match:
                return ()
            operator = CONVERSIONS[match["before"] or match["after"]]
            unit = match["u1"] or match["u2"]
            value = decimal_value(match["n1"] or match["n2"]) * Decimal(FEATURES[key].units[unit])
            result.append(Bound(key, operator, value))
            rest = rest[match.end():].strip(" ,;.")
            if rest:
                conjunction = re.match(r"^(?:но|и)\s+", rest)
                if not conjunction:
                    return ()
                rest = rest[conjunction.end():]
        return tuple(result)
    return ()


@lru_cache(maxsize=1)
def catalog_bounds():
    result = {}
    with LABELS.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            # Leaf criteria are reliable for the entire code. Parent text
            # recovered from PDF may have ambiguous inheritance.
            bounds = segment_bounds(row["leaf_name"])
            if row["code"][:2] != "01":
                bounds = tuple(bound for bound in bounds if bound.feature != "animal_mass")
            if bounds:
                result[row["code"]] = bounds
    return result


@lru_cache(maxsize=1)
def evidence_patterns():
    return {
        key: re.compile(
            rf"(?<!\w)(?:{feature.attribute})\s*(?:[:=]|составляет|равн(?:а|о|ен))?\s*"
            rf"(?P<number>{NUMBER})\s*(?P<unit>{unit_pattern(feature)})(?![\w/])"
        )
        for key, feature in FEATURES.items()
    }


def product_facts(description, answers):
    text = normalize(description)
    evidence = {key: set() for key in FEATURES}
    for key, pattern in evidence_patterns().items():
        for match in pattern.finditer(text):
            before = text[max(0, match.start() - 32):match.start()]
            after = text[match.end():match.end() + 16]
            if re.search(r"\b(?:не|до|от|около|примерно|минимальн\w*|максимальн\w*)\s*$", before):
                continue
            if key == "package_volume" and not re.search(
                r"\b(?:упаков\w*|тар[аеуы]|бутыл\w*|флакон\w*|канистр\w*|бочк\w*)\b", text
            ):
                continue
            if key == "animal_mass" and not re.search(r"\b(?:животн\w*|скот|корова|бык|телен\w*|лошад\w*)\b", text):
                continue
            if key == "diameter" and re.search(r"\b(?:наружн\w*|внутренн\w*)\s*$", before):
                continue
            if key == "voltage" and re.search(r"\b(?:катушк\w*|обмотк\w*|управлени\w*)\b", before + match.group(0) + after):
                continue
            if key == "grammage" and match["unit"] == "г" and "1 м" not in match.group(0):
                continue
            if re.match(r"\s*(?:[-–—/]|или\b|до\s+\d)", after):
                continue
            value = decimal_value(match["number"]) * Decimal(FEATURES[key].units[match["unit"]])
            if FEATURES[key].unit != "%" or value <= 100:
                evidence[key].add(value)
    by_question = {feature.question: key for key, feature in FEATURES.items()}
    for answer in answers or []:
        if not isinstance(answer, dict):
            continue
        key = by_question.get(answer.get("question"))
        raw = str(answer.get("answer") or "").strip()
        if key and re.fullmatch(NUMBER, raw):
            value = decimal_value(raw)
            if value >= 0 and (FEATURES[key].unit != "%" or value <= 100):
                evidence[key].add(value)
    return {key: values.pop() for key, values in evidence.items() if len(values) == 1}


@lru_cache(maxsize=1)
def residual_siblings():
    families = defaultdict(list)
    with LABELS.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            parent, separator, leaf = row["full_name"].rpartition(" → ")
            if separator and normalize(leaf) == normalize(row["leaf_name"]):
                families[(row["code"][:6], normalize(parent))].append(row)
    result = {}
    bounds = catalog_bounds()
    for siblings in families.values():
        if len(siblings) != 2:
            continue
        residual = [row for row in siblings if normalize(row["leaf_name"]) in {"прочие", "прочий", "прочая", "прочее"}]
        specific = [row for row in siblings if row["code"] in bounds]
        if len(residual) == len(specific) == 1:
            result[residual[0]["code"]] = specific[0]["code"]
    return result


def residual_conflict(code, facts, day):
    # A residual branch must exclude the sibling with an exactly equivalent
    # parent and a single explicit numeric criterion.
    from .catalog import catalog_periods
    from .seasonal import in_season

    sibling = residual_siblings().get(code)
    if not sibling or not in_season(sibling, day) or not any(
        start <= day and (end is None or day <= end)
        for start, end in catalog_periods().get(sibling, ())
    ):
        return False, ()
    criteria = catalog_bounds()[sibling]
    missing = tuple(bound for bound in criteria if bound.feature not in facts)
    if any(not bound.accepts(facts[bound.feature]) for bound in criteria if bound.feature in facts):
        return False, ()
    return not missing, missing


def incompatible_bounds(code, facts):
    return tuple(bound for bound in catalog_bounds().get(code, ())
                 if bound.feature in facts and not bound.accepts(facts[bound.feature]))


def missing_bounds(code, facts):
    return tuple(bound for bound in catalog_bounds().get(code, ()) if bound.feature not in facts)


def shared_missing_features(choices, facts):
    if not choices:
        return []
    heading = choices[0]["code"][:4]
    same_heading = [choice["code"] for choice in choices if choice["code"].startswith(heading)]
    if len(same_heading) < 2:
        return []
    bounds = catalog_bounds()
    residuals = residual_siblings()
    common = set.intersection(*(
        {bound.feature for bound in bounds.get(code, ()) + bounds.get(residuals.get(code), ())}
        for code in same_heading
    ))
    return [key for key in FEATURES if key in common and key not in facts]


def numeric_question(key):
    feature = FEATURES[key]
    return {"question": feature.question, "input_type": "number", "unit": feature.unit}
