from datetime import date, datetime, timezone as utc
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from api.models import ProductRequest
from api.services.analysis.catalog import check_proposed_code, classification_date
from api.services.analysis.seasonal import seasonal_periods, in_season
from api.services.apple_details import STATE, STATES, PURPOSE, PURPOSES, VARIETY, VARIETIES
from api.services.catalog_search import catalog_candidates, add_catalog_choices
from api.services.classification_context import question_context
from api.views.analysis import analyze_product_view, generate_questions_view


class SeasonalTests(SimpleTestCase):
    def test_calendar_boundaries(self):
        periods = seasonal_periods()
        self.assertEqual(len(periods), 120)
        for code, valid, invalid in (
            ("0702000007", date(2026, 12, 20), date(2026, 12, 21)),
            ("0707000501", date(2024, 2, 29), date(2024, 3, 1)),
            ("0709601002", date(2026, 1, 1), date(2026, 4, 1)),
            ("0808101000", date(2026, 12, 15), date(2026, 12, 16)),
            ("0808108007", date(2026, 12, 1), date(2026, 11, 30)),
            ("1701121001", date(2026, 6, 30), date(2026, 7, 1)),
        ):
            with self.subTest(code=code):
                self.assertTrue(in_season(code, valid))
                self.assertFalse(in_season(code, invalid))
                self.assertEqual(check_proposed_code(code, valid)[0], code)
                self.assertIsNone(check_proposed_code(code, invalid)[0])

    def test_moscow_date(self):
        with patch("api.services.analysis.catalog.timezone.now",
                   return_value=datetime(2026, 12, 17, 22, 30, tzinfo=utc.utc)):
            self.assertEqual(classification_date(), date(2026, 12, 18))

    def test_apple_candidates(self):
        for day, expected in (
            (date(2026, 1, 1), "0808108001"), (date(2026, 4, 1), "0808108002"),
            (date(2026, 7, 1), "0808108003"), (date(2026, 8, 1), "0808108005"),
            (date(2026, 12, 18), "0808108007"),
        ):
            with self.subTest(day=day):
                choices = catalog_candidates({"description": "Свежие десертные яблоки Голден Делишес"}, day)
                self.assertEqual([row["code"] for row in choices], [expected])
        choices = catalog_candidates({"description": "Свежие яблоки для производства сидра, навалом"}, date(2026, 12, 15))
        self.assertEqual([row["code"] for row in choices], ["0808101000"])
        choices = catalog_candidates({"description": "Свежие десертные яблоки Антоновка"}, date(2026, 12, 18))
        self.assertEqual([row["code"] for row in choices], ["0808108008"])

    def test_fresh_seasonal_vegetables(self):
        for description, day, expected in (
            ("Свежие томаты", date(2026, 12, 20), "0702000007"),
            ("Свежие томаты", date(2026, 12, 21), "0702000009"),
            ("Свежие огурцы", date(2026, 2, 28), "0707000501"),
            ("Свежий сладкий перец", date(2026, 10, 1), "0709601002"),
        ):
            with self.subTest(description=description, day=day):
                choices = catalog_candidates({"description": description}, day)
                self.assertEqual([row["code"] for row in choices], [expected])

    def test_prepared_tomato_products_do_not_use_fresh_branch_only(self):
        codes = [row["code"] for row in catalog_candidates(
            {"description": "Томатный соус из свежих томатов"}, date(2026, 12, 18)
        )]
        self.assertIn("2103200000", codes)

    def test_prompt_context_has_rules_date_and_group(self):
        day = date(2026, 12, 18)
        data = {"description": "Свежие десертные яблоки Голден Делишес", "classification_date": day.isoformat()}
        data["catalog_candidates"] = catalog_candidates(data, day)
        for prompt in (add_catalog_choices("Ответ JSON", data), question_context(data["description"], day)):
            self.assertIn("18.12.2026", prompt)
            self.assertIn("ОПИ 1–3", prompt)
            self.assertIn("ГРУППА 08", prompt)
            self.assertIn("0808108007", prompt)
            self.assertNotIn("0808108005", prompt)


class AppleFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="apple-test")
        self.factory = APIRequestFactory()

    def post(self, view, payload):
        request = self.factory.post("/", payload, format="json")
        force_authenticate(request, user=self.user)
        return view(request)

    @patch("api.views.analysis.generate_questions", return_value=[
        {"question": "Какой сорт яблок?", "options": ["Голден Делишес", "Прочие"]},
    ])
    def test_questions_on_selected_date(self, generate):
        response = self.post(generate_questions_view, {"description": "Свежие яблоки", "classification_date": "2026-12-10"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["classification_date"], "2026-12-10")
        self.assertEqual([q["question"] for q in response.data["questions"]], [PURPOSE, VARIETY])
        self.assertEqual(generate.call_args.kwargs["day"], date(2026, 12, 10))
        response = self.post(generate_questions_view, {"description": "Свежие яблоки", "classification_date": "2026-12-18"})
        self.assertEqual([q["question"] for q in response.data["questions"]], [VARIETY])

    @patch("api.services.analysis.pipeline.run_models")
    def test_unknown_variety_does_not_get_code(self, models):
        product = ProductRequest.objects.create(user=self.user, description="Свежие яблоки")
        response = self.post(analyze_product_view, {
            "request_id": product.pk, "description": product.description,
            "classification_date": "2026-12-18", "answers": [{"question": VARIETY, "answer": VARIETIES[-1]}],
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["final"]["recommended_code"], "Уточнить")
        self.assertEqual(product.final.classification_date, date(2026, 12, 18))
        models.assert_not_called()

    @patch("api.services.analysis.pipeline.make_final_decision", return_value={"recommended_code": "0808108007"})
    @patch("api.services.analysis.pipeline.run_models")
    def test_wrong_season_is_rejected(self, models, final):
        models.return_value = ({"tnved_code": "0808108005"}, *[{"tnved_code": "0808108007"} for _ in range(3)])
        product = ProductRequest.objects.create(user=self.user, description="Свежие яблоки")
        response = self.post(analyze_product_view, {
            "request_id": product.pk, "description": product.description, "classification_date": "2026-12-18",
            "answers": [{"question": VARIETY, "answer": VARIETIES[0]}],
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["openai"]["tnved_code"], "-")
        self.assertEqual(response.data["final"]["recommended_code"], "0808108007")
        self.assertEqual(models.call_args.args[0]["classification_date"], "2026-12-18")
        self.assertEqual(product.final.classification_date, date(2026, 12, 18))
