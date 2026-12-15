import re

from ..analysis.catalog import normalize_proposed_code


MARKETPLACE_SOURCES = {"wildberries", "yandex_market"}


def marketplace_code(source, value):
    code = normalize_proposed_code(value)
    if isinstance(source, str) and source in MARKETPLACE_SOURCES and code:
        return {"source": source, "code": code}
    return None


def is_tnved_label(name):
    if not isinstance(name, str):
        return False
    label = re.sub(r"[\s.():-]", "", name.casefold())
    return label in {"тнвэд", "кодтнвэд", "тнвэдеаэс", "кодтнвэдеаэс"}


def extract_marketplace_code(source, characteristics):
    for name, value in characteristics:
        if is_tnved_label(name):
            result = marketplace_code(source, value)
            if result:
                return result
    return None


def parse_yandex_characteristics_text(text):
    """Extract a labeled code and keep it separate from model input."""
    lines = [line for line in text.splitlines() if line.strip()]
    description = []
    codes = set()
    product_fields = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        label, separator, value = line.partition(":")
        if is_tnved_label(label):
            if not value.strip() and index + 1 < len(lines):
                next_code = normalize_proposed_code(lines[index + 1])
                if next_code:
                    codes.add(next_code)
                    index += 2
                    continue
            code = normalize_proposed_code(value) if separator else None
            if code:
                codes.add(code)
            elif value.strip():
                description.append(line)
        else:
            description.append(line)
            field = label.strip().casefold()
            if field in {"название", "наименование", "бренд", "средство", "тип средства"}:
                field_value = value.strip() if separator else (
                    lines[index + 1].strip() if index + 1 < len(lines) else ""
                )
                if 0 < len(field_value) <= 120 and not is_tnved_label(field_value):
                    product_fields.setdefault(field, field_value)
        index += 1

    metadata = marketplace_code("yandex_market", codes.pop()) if len(codes) == 1 else None
    title = product_fields.get("название") or product_fields.get("наименование")
    if not title:
        kind = product_fields.get("средство") or product_fields.get("тип средства")
        title = " ".join(filter(None, (kind, product_fields.get("бренд"))))
    if title:
        description.insert(0, f"Название: {title[0].upper()}{title[1:]}")
    return "\n".join(description).strip(), metadata
