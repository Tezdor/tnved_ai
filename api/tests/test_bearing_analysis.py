from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from api.models import ProductRequest
from api.services.analysis.industrial_rules import BALL, BANDS, PURPOSE, REGULAR
from api.services.bearing_details import (
    HOUSING_OPTIONS, HOUSING_QUESTION, SUBTYPE_OPTIONS, SUBTYPE_QUESTION, TYPE_OPTIONS, TYPE_QUESTION,
)
from api.views.analysis import analyze_product_view, generate_questions_view


DESCRIPTION = "Стальной подшипник, диаметр свыше 30 мм, рабочая нагрузка меньше 1000 Н."


class BearingAnalysisTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="bearing-test")
        self.factory = APIRequestFactory()

    def request(self, view, payload, *, format="json"):
        request = self.factory.post("/", payload, format=format)
        force_authenticate(request, user=self.user)
        return view(request)

    @patch("api.views.analysis.generate_questions", return_value=[])
    def test_questions_and_unknown_answers(self, generate):
        response = self.request(generate_questions_view, {"description": DESCRIPTION}, format="multipart")
        self.assertEqual(response.status_code, 200)
        self.assertIn(BALL, [q["question"] for q in response.data["questions"]])
        self.assertIn(PURPOSE, [q["question"] for q in response.data["questions"]])
        self.assertEqual(response.data["questions"][:3], [
            {"question": TYPE_QUESTION, "options": list(TYPE_OPTIONS)},
            {"question": HOUSING_QUESTION, "options": list(HOUSING_OPTIONS)},
            {"question": SUBTYPE_QUESTION, "options": list(SUBTYPE_OPTIONS),
             "show_if": {"question": TYPE_QUESTION, "answer": TYPE_OPTIONS[1]},
             "also_if": {"question": HOUSING_QUESTION, "answer": HOUSING_OPTIONS[1]}},
        ])
        for kind, housing, missing in (
            ("Не знаю", "Не знаю", "какого типа подшипник и поставляется ли он в сборе с корпусом"),
            (TYPE_OPTIONS[0], "Не знаю", "поставляется ли он в сборе с корпусом"),
            ("Не знаю", HOUSING_OPTIONS[1], "какого типа подшипник"),
        ):
            with self.subTest(kind=kind, housing=housing), patch("api.services.analysis.pipeline.run_models") as models:
                product = ProductRequest.objects.create(user=self.user, description=DESCRIPTION)
                response = self.request(analyze_product_view, {
                    "request_id": product.pk, "description": DESCRIPTION, "classification_date": "2026-12-13",
                    "answers": [{"question": TYPE_QUESTION, "answer": kind},
                                {"question": HOUSING_QUESTION, "answer": housing}],
                })
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["final"]["recommended_code"], "Уточнить")
                self.assertIn(missing, response.data["final"]["reasoning"])
                self.assertEqual(product.final.recommended_code, "Уточнить")
                models.assert_not_called()

    @patch("api.services.analysis.pipeline.make_final_decision", return_value={"recommended_code": "8482109008"})
    @patch("api.services.analysis.pipeline.run_models", return_value=({"tnved_code": "8482109008"},) * 4)
    def test_confirmed_bearing_without_housing_excludes_housing_codes(self, models, decision):
        product = ProductRequest.objects.create(user=self.user, description=DESCRIPTION)
        response = self.request(analyze_product_view, {
            "request_id": product.pk, "description": DESCRIPTION, "classification_date": "2026-12-13",
            "answers": [{"question": TYPE_QUESTION, "answer": TYPE_OPTIONS[0]},
                        {"question": HOUSING_QUESTION, "answer": HOUSING_OPTIONS[1]},
                        {"question": BALL, "answer": BANDS[2]},
                        {"question": PURPOSE, "answer": REGULAR}],
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["final"]["recommended_code"], "8482109008")
        candidates = models.call_args.args[0]["catalog_candidates"]
        self.assertTrue(candidates)
        self.assertTrue(all(row["code"].startswith("848210") for row in candidates))

    @patch("api.services.analysis.pipeline.make_final_decision", return_value={"recommended_code": "8482400009"})
    @patch("api.services.analysis.pipeline.run_models", return_value=({"tnved_code": "8482400009"},) * 4)
    def test_roller_subtype_controls_analysis(self, models, decision):
        for subtype in ("Не знаю", None, "Игольчатый"):
            with self.subTest(subtype=subtype):
                product = ProductRequest.objects.create(user=self.user, description=DESCRIPTION)
                response = self.request(analyze_product_view, {
                    "request_id": product.pk, "description": DESCRIPTION, "classification_date": "2026-12-13",
                    "answers": [{"question": TYPE_QUESTION, "answer": TYPE_OPTIONS[1]},
                                {"question": HOUSING_QUESTION, "answer": HOUSING_OPTIONS[1]},
                                {"question": PURPOSE, "answer": REGULAR},
                                {"question": SUBTYPE_QUESTION, "answer": subtype}],
                })
                self.assertEqual(response.status_code, 200)
                if subtype != "Игольчатый":
                    self.assertEqual(response.data["final"]["recommended_code"], "Уточнить")
                    self.assertIn("какого подтипа", response.data["final"]["reasoning"])
                    self.assertEqual(product.final.recommended_code, "Уточнить")
                    models.assert_not_called()
                else:
                    self.assertEqual(response.data["final"]["recommended_code"], "8482400009")
                    candidates = models.call_args.args[0]["catalog_candidates"]
                    self.assertTrue(candidates)
                    self.assertTrue(all(row["code"].startswith("848240") for row in candidates))
