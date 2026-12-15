from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory

from api.services.parser.playwright_utils import MarketplaceAccessDenied
from api.services.parser.yandex_market import parse_yandex_market
from api.views.parser import parse_product_view


CARD = "https://market.yandex.ru/card/tonik-indian-heart-uvlazhnyayushchiy-dlya-litsa/102946092513"


class YandexMarketParserTests(SimpleTestCase):
    @patch("api.views.parser.parse_product_page", wraps=parse_yandex_market)
    def test_verification_page_is_not_read_as_product(self, parse):
        page = Mock(url=CARD)
        page.title.return_value = "Вы не робот?"
        runtime, browser = Mock(), Mock()
        with (
            patch("api.services.parser.yandex_market.get_page", return_value=(runtime, browser, page)),
            patch("api.services.parser.yandex_market.close_page") as close,
        ):
            request = APIRequestFactory().post("/api/parse_product/", {"url": CARD}, format="json")
            response = parse_product_view(request)

        self.assertEqual(response.status_code, 503)
        self.assertIn("Яндекс Маркет временно ограничил доступ", response.data["error"])
        self.assertNotIn("image_url", response.data)
        page.locator.assert_not_called()
        close.assert_called_once_with(runtime, browser)

    def test_reads_code_from_specifications_page(self):
        page = Mock(url=CARD)
        page.title.return_value = "Тоник INDIAN HEART"
        page.goto.return_value = Mock(ok=True)
        page.locator.return_value.evaluate_all.side_effect = [
            [("Тип", "тоник")], [("Код ТН ВЭД", "3304990000")],
        ]
        with (
            patch("api.services.parser.yandex_market.get_page", return_value=(Mock(), Mock(), page)),
            patch("api.services.parser.yandex_market.close_page"),
        ):
            result = parse_yandex_market(CARD)

        page.goto.assert_called_once_with(CARD + "/spec", wait_until="domcontentloaded", timeout=15000)
        self.assertEqual(result["marketplace_tnved"], {"source": "yandex_market", "code": "3304990000"})
        self.assertEqual(result["specifications"], {"Тип": "тоник"})

    @patch("api.views.parser.parse_product_page", side_effect=MarketplaceAccessDenied)
    def test_upstream_access_denial_has_a_clear_api_error(self, parse):
        request = APIRequestFactory().post("/api/parse_product/", {"url": CARD}, format="json")
        response = parse_product_view(request)
        self.assertEqual(response.status_code, 503)
        self.assertIn("Яндекс Маркет временно ограничил доступ", response.data["error"])
