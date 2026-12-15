import logging
import os
import re
from decimal import Decimal

import requests


logger = logging.getLogger(__name__)


def lookup_duty(code):
    """Return a formatted duty and lookup status for a recommended TN VED code."""
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{10}", code):
        return "", "invalid_code"

    url = os.getenv("TNVED_RATE_URL")
    if not url:
        return "", "disabled"

    try:
        response = requests.post(
            url,
            json={"code": code},
            timeout=(0.5, 1.0),
            allow_redirects=False,
        )
        if response.status_code == 404:
            return "", "not_found"
        if response.status_code == 409:
            return "", "not_scalar"
        if response.status_code != 200:
            logger.warning("Tariff service returned HTTP %s", response.status_code)
            return "", "unavailable"

        payload = response.json(parse_float=Decimal)
    except (requests.RequestException, ValueError) as error:
        logger.warning("Tariff service failed (%s)", type(error).__name__)
        return "", "unavailable"

    rate = payload.get("rate") if isinstance(payload, dict) else None
    if type(rate) is int:
        rate = Decimal(rate)
    if not isinstance(rate, Decimal) or not rate.is_finite() or rate < 0:
        logger.warning("Tariff service returned an invalid rate")
        return "", "unavailable"
    if rate.is_zero():
        return "0%", "ok"
    if not -18 <= rate.adjusted() <= 18:
        return "", "unavailable"
    formatted = format(rate.normalize(), "f") + "%"
    if len(formatted) > 20:
        return "", "unavailable"
    return formatted, "ok"
