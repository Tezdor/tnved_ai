import csv
import re
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

from django.utils import timezone
from zoneinfo import ZoneInfo

from .seasonal import in_season


FIRST_DATE = date(2022, 1, 1)
VERIFIED_THROUGH = date(2026, 12, 31)
CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "tnved_periods.csv"


def classification_date(value=None):
    if value is None:
        day = timezone.localdate(timezone=ZoneInfo("Europe/Moscow"))
    else:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Передайте дату классификации в формате ГГГГ-ММ-ДД.")
        try:
            day = date.fromisoformat(value)
        except ValueError as error:
            raise ValueError("Передайте существующую дату классификации.") from error

    if not FIRST_DATE <= day <= VERIFIED_THROUGH:
        raise ValueError(
            f"Справочник покрывает даты с {FIRST_DATE:%d.%m.%Y} "
            f"по {VERIFIED_THROUGH:%d.%m.%Y}. Для выбранной даты нужен другой выпуск."
        )
    return day


def normalize_proposed_code(value):
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(r"[0-9\s-]+", value):
        return None
    code = re.sub(r"[\s-]", "", value)
    return code if len(code) == 10 else None


@lru_cache(maxsize=1)
def catalog_periods():
    periods = defaultdict(list)
    with CATALOG_PATH.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            code = row["code"]
            start = date.fromisoformat(row["record_start"])
            end = row["record_end_inclusive"]
            periods[code].append((start, date.fromisoformat(end) if end else None))
    return dict(periods)


def check_proposed_code(value, day):
    code = normalize_proposed_code(value)
    if code is None:
        return None, "Модель не предложила корректный десятизначный код ТН ВЭД."

    periods = catalog_periods().get(code)
    if periods is None:
        return None, f"Код {code} отсутствует в справочнике ТН ВЭД."
    if not any(start <= day and (end is None or day <= end) for start, end in periods):
        return None, f"Код {code} не действует на {day:%d.%m.%Y}."

    if not in_season(code, day):
        return None, f"Код {code} не применим в сезон на {day:%d.%m.%Y}."

    return code, None
