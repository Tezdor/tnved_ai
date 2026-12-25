"""Recurring calendar restrictions from the complete local nomenclature labels."""
import csv
import re
from calendar import monthrange
from functools import lru_cache
from pathlib import Path


LABELS = Path(__file__).resolve().parents[2] / "data" / "tnved_labels.csv"
MONTHS = dict(zip("января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split(), range(1, 13)))
MONTH_PATTERN = "|".join(MONTHS)
PERIOD = re.compile(
    rf"\bс\s+(\d{{1,2}})\s+({MONTH_PATTERN})\s+по\s+(\d{{1,2}}|конец)\s+({MONTH_PATTERN})\b",
    re.IGNORECASE,
)


@lru_cache(maxsize=1)
def seasonal_periods():
    result = {}
    with LABELS.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            intervals = {
                (MONTHS[start_month], int(start), MONTHS[end_month], end)
                for start, start_month, end, end_month in PERIOD.findall((row["full_name"] + " " + row["leaf_name"]).lower())
            }
            if intervals:
                result[row["code"]] = intervals
    return result


def in_season(code, day):
    current = (day.month, day.day)
    for start_month, start_day, end_month, end in seasonal_periods().get(code, ()):
        start = (start_month, start_day)
        finish = (end_month, monthrange(day.year, end_month)[1] if end == "конец" else int(end))
        if start <= finish:
            if not start <= current <= finish:
                return False
        elif not (current >= start or current <= finish):
            return False
    return True
