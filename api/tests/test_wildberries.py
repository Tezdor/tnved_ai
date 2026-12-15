from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from api.services.parser.wb_api import WildberriesAPI
from api.services.parser.wildberries import parse_wildberries


class WildberriesImageTests(SimpleTestCase):
    def test_extracts_labeled_code_from_full_name_without_passing_it_to_models(self):
        data = {"nm_id": 1566726034, "options": [
            {"name": "Полное наименование товара", "value": "Camay, аэрозоль 200 мл ТН ВЭД 3307 20 000 0"},
        ]}
        with (
            patch.object(WildberriesAPI, "get_card", return_value=(data, "https://basket-48.wbcontent.net")),
            patch.object(WildberriesAPI, "get_detail"),
            patch.object(WildberriesAPI, "test_image_hosts", return_value=None),
        ):
            result = parse_wildberries("https://www.wildberries.ru/catalog/1566726034/detail.aspx")

        self.assertEqual(result["marketplace_tnved"], {"source": "wildberries", "code": "3307200000"})
        self.assertEqual(result["options"][0]["value"], "Camay, аэрозоль 200 мл")

    def test_search_starts_on_card_host_and_falls_back_to_other_hosts(self):
        article = 943465850
        first = "https://basket-01.wbcontent.net"
        card_host = "https://basket-40.wbcontent.net"
        last = "https://basket-60.wbcontent.net"
        product_url = f"https://www.wildberries.ru/catalog/{article}/detail.aspx"

        for photo_host in (card_host, last):
            with self.subTest(photo_host=photo_host):
                image_requests = []

                def get(url, **kwargs):
                    if url.endswith("/card.json"):
                        if url.startswith(card_host):
                            return Mock(status_code=200, json=Mock(return_value={"nm_id": article}))
                        return Mock(status_code=404)
                    if "/images/" in url:
                        image_requests.append(url)
                        return Mock(status_code=200 if url.startswith(photo_host) else 404)
                    return Mock(status_code=404, text="")

                with (
                    patch.object(WildberriesAPI, "HOSTS", [first, card_host, last]),
                    patch("api.services.parser.wb_api.requests.get", side_effect=get),
                ):
                    result = parse_wildberries(product_url)

                expected_hosts = [card_host] if photo_host == card_host else [card_host, first, last]
                suffix = f"/vol9434/part943465/{article}/images/c516x688/1.webp"
                self.assertEqual(image_requests, [host + suffix for host in expected_hosts])
                self.assertEqual(result["image_url"], photo_host + suffix)
