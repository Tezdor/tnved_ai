"""Separate estimates for explicitly confirmed independent machines."""
import re
from concurrent.futures import ThreadPoolExecutor

from .compound_rules import YES, ask, response
from .catalog import check_proposed_code
from .categorical_rules import labels_inventory
from .quantitative_rules import normalize

MODELS = ("openai", "deepseek", "gigachat", "yandex")
# A match identifies a function only. No classification without confirmation.
RULES = (
    (r"депаллетизатор\w*", "Депаллетизатор", "", "Уточните способ снятия груза и тип привода."),
    (r"(?:машин\w* розлива|розлив(?!а)\b|наполнитель\w*|филлер\w*)", "Розлив", "8422300008",
     "Розлив пищевых напитков в бутылки или банки, менее 30 000 ёмкостей в час?"),
    (r"этикетировщик\w*|этикетировочн\w* машин\w*", "Этикетировщик", "8422300008",
     "Этикетирование пищевых бутылок или банок, менее 30 000 ёмкостей в час?"),
    (r"рентгеновск\w* (?:инспектор|аппарат|сканер)\w*", "Рентгеновский инспектор", "9022190000",
     "Рентгеновский аппарат контролирует продукцию вне медицины и ветеринарии?"),
    (r"упаковщик\w*|упаковочн\w* машин\w*", "Упаковщик", "", "Уточните вид тары, способ упаковки и производительность."),
    (r"cip|сип-мойк\w*", "CIP", "", "Нужны схема мойки, состав и принцип работы установки."),
    (r"роликов\w* конвейер\w*", "Роликовый конвейер", "8428392000",
     "Роликовый конвейер непрерывного действия для грузов, вне подземных работ?"),
    (r"ленточн\w* конвейер\w*", "Ленточный конвейер", "8428330000",
     "Ленточный конвейер непрерывного действия для грузов, вне подземных работ?"),
    (r"фильтр\w* напитков", "Фильтр напитков", "8421220000",
     "Установка фильтрует напитки, кроме воды?"),
)


def detect(description):
    text = normalize(description or "")
    if not re.match(r"^(?:название\s*:\s*)?(?:(?:производственная|технологическая|автоматическая|промышленная) )?(?:линия|комплекс)\b", text):
        return []
    if re.search(r"\b(?:моноблок\w*|един\w* функциональн\w* блок\w*|встроенн\w*|без|кроме|исключая|разобран\w*|не входит|не включ\w*)\b", text):
        return []
    if re.search(r"\b(?:линия одежды|кредитная линия|игрушечн\w*|макет\w*|муляж\w*|не поставля\w*|отсутству\w*)\b", text):
        return []
    if re.search(r"\b(?:медицинск\w*|фармацевтическ\w*|ветеринарн\w*)\b", text):
        return []
    found = []
    for pattern, *unit in RULES:
        match = re.search(r"\b(?:" + pattern + r")\b", text)
        if match:
            found.append((match.start(), unit))
    rates = re.findall(r"\b(\d[\d ]*)\s*(?:бутыл\w*|банок|емкост\w*|шт\.?)\s*(?:в час|/ч)\b", text)
    if any(len(n.replace(" ", "")) > 5 or int(n.replace(" ", "")) >= 30000 for n in rates):
        for _, u in found:
            if u[1] == "8422300008":
                u[1:] = ["", "Уточните скорость каждой машины, давление и совмещённые операции."]
    return [u for _, u in sorted(found)] if len(found) >= 2 else []


def confirmation(units):
    return "Оценить машины по отдельности? Разделите их только при самостоятельных функциях: " + ", ".join(u[0] for u in units) + "."


def questions(units):
    return [ask(confirmation(units))] + [ask(prompt) for _, code, prompt in units if code]


def analyze(units, answers, day, run_models, validate):
    def one(unit):
        name, code, prompt = unit
        row = dict(name=name, code="Уточнить", models={}, reasoning=prompt)
        if not code:
            return row
        if response(answers, prompt) != YES:
            row["reasoning"] = "Уточните назначение и параметры по паспорту. " + prompt
            return row
        _, error = check_proposed_code(code, day)
        if error or code not in labels_inventory():
            row["reasoning"] = "Проверьте действие кода на выбранную дату."
            return row
        data = dict(description=name + ". " + prompt.rstrip("?") + ".", answers=[], vision_data=None,
                    classification_date=day.isoformat(),
                    catalog_candidates=[dict(code=code, name=labels_inventory()[code]["full_name"])])
        raw = run_models(data)
        for key, result in zip(MODELS, raw):
            row["models"][key] = validate(result, day, {code})["tnved_code"]
        if all(r.get("_unavailable") for r in raw):
            row["reasoning"] = "Модели временно недоступны."
        elif list(row["models"].values()).count(code) >= 2:
            row.update(code=code, reasoning="Подтверждён признак: " + prompt.rstrip("?") + ".")
        else:
            row["reasoning"] = "Менее двух подтверждений кода. Проверьте паспорт машины."
        return row

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(one, units))
    attempted = [r for r in rows if r["models"]]
    result = "По узлам" if any(r["code"].isdigit() for r in rows) else "Уточнить"
    summary = "\n".join(r["name"] + " — " + r["code"] + ". " + r["reasoning"] for r in rows)
    if attempted and all(r["reasoning"] == "Модели временно недоступны." for r in attempted):
        result, summary = "", "Модели временно недоступны. Попробуйте позже"
    models = [dict(tnved_code="-", confidence=0, title="По узлам",
                   reasoning="\n".join(r["name"] + " — " + r["models"].get(key, "не запрашивался") for r in rows))
              for key in MODELS]
    return (*models, dict(components=rows, recommended_code=result, confidence=0, supported_by=[],
                          classification_date=day.isoformat(), catalog_candidates=[], reasoning=summary))
