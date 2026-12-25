from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from api.models import FinalResult, ProductRequest
from api.services.parser.marketplace_code import extract_marketplace_code
from api.views.analysis import generate_questions_view
from api.views.history import history_view


class MarketplaceCodeTests(TestCase):
    @patch("api.views.analysis.generate_questions", return_value=[])
    def test_import_reads_code_from_tonic_text_and_keeps_it_out_of_model_input(self, generate):
        user = get_user_model().objects.create_user(username="yandex-import-test")
        text = (
            "Бренд\nINDIAN HEART\nОбъем\n150 мл\nСредство\nтоник\n"
            "Документы и сертификаты\nКод ТН ВЭД\n\n3304990000\nGTIN\n2039184614602"
        )
        request = APIRequestFactory().post("/api/generate-questions/", {
            "description": text, "marketplace_text_import": "yandex_market",
        })
        force_authenticate(request, user=user)
        response = generate_questions_view(request)

        self.assertEqual(response.status_code, 200)
        product = ProductRequest.objects.get(pk=response.data["request_id"])
        self.assertEqual(product.marketplace_tnved, {"source": "yandex_market", "code": "3304990000"})
        self.assertEqual(product.description, response.data["description"])
        self.assertTrue(product.description.startswith("Название: Тоник INDIAN HEART\n"))
        self.assertIn("INDIAN HEART", product.description)
        self.assertIn("2039184614602", product.description)
        self.assertNotIn("3304990000", product.description)
        self.assertEqual(generate.call_args.args, (product.description,))
        self.assertIn("day", generate.call_args.kwargs)

    def test_reads_labeled_characteristic_from_both_marketplaces(self):
        for source, label in (("wildberries", "ТН ВЭД"), ("yandex_market", "Код ТН ВЭД ЕАЭС:")):
            with self.subTest(source=source):
                self.assertEqual(
                    extract_marketplace_code(source, [(label, "6109 10 000 0")]),
                    {"source": source, "code": "6109100000"},
                )
                self.assertIsNone(extract_marketplace_code(source, [("Артикул", "6109100000")]))
                self.assertIsNone(extract_marketplace_code(source, [(label, "6109")]))

    @patch("api.views.analysis.generate_questions", return_value=[])
    def test_marketplace_source_is_saved_and_returned_in_history(self, generate):
        user = get_user_model().objects.create_user(username="marketplace-test")
        factory = APIRequestFactory()
        marketplace = {"source": "wildberries", "code": "6109100000"}

        for fields, expected in (({"marketplace_source": "wildberries", "marketplace_code": "6109100000"},
                                  marketplace), ({}, None)):
            request = factory.post("/api/generate-questions/", {"description": "Футболка", **fields})
            force_authenticate(request, user=user)
            response = generate_questions_view(request)
            self.assertEqual(response.status_code, 200)
            product = ProductRequest.objects.get(pk=response.data["request_id"])
            self.assertEqual(product.marketplace_tnved, expected)
            FinalResult.objects.create(request=product, recommended_code="6109100000", confidence=95)

        request = factory.get("/api/history/")
        force_authenticate(request, user=user)
        history = history_view(request)
        self.assertEqual([entry["marketplace_tnved"] for entry in history.data], [None, marketplace])
