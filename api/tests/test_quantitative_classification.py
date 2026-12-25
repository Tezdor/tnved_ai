from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from api.models import ProductRequest
from api.services.analysis.quantitative_rules import (
    catalog_bounds, incompatible_bounds, missing_bounds, numeric_question, product_facts,
)
from api.services.analysis.pipeline import validate_model_result
from api.services.analysis.product_constraints import rule_questions
from api.services.analysis.coffee_details import CAFFEINE, FORM, ROAST, SPECIES
from api.services.catalog_search import catalog_candidates
from api.views.analysis import analyze_product_view, generate_questions_view


DAY = date(2026, 12, 18)


class QuantitativeTests(SimpleTestCase):
    def test_numeric_catalog_and_unit_conversion(self):
        self.assertGreater(len(catalog_bounds()), 280)
        self.assertEqual(product_facts("Толщина 0,15 мм", [])["thickness"], Decimal("0.15"))
        facts = product_facts("Масса нетто одной первичной упаковки 2,5 кг", [])
        self.assertEqual(facts["package_mass"], Decimal("2500"))
        self.assertFalse(incompatible_bounds("0402211100", facts))
        self.assertTrue(incompatible_bounds("0402211100", {"package_mass": Decimal("2500.01")}))
        self.assertTrue(missing_bounds("0402211100", {}))

    def test_ambiguous_measurements_are_not_facts(self):
        self.assertNotIn("diameter", product_facts("Внутренний диаметр 10 мм", []))
        self.assertNotIn("thickness", product_facts("Толщина 1-2 мм", []))
        self.assertNotIn("voltage", product_facts("Напряжение катушки 24 В", []))
        self.assertNotIn("thickness", product_facts("Толщина 1 мм, толщина 2 мм", []))

    def test_residual_branch_requires_exclusion_of_specific_sibling(self):
        from api.services.analysis.quantitative_rules import residual_conflict
        self.assertTrue(residual_conflict("0402211800", {"package_mass": Decimal("2500")}, DAY)[0])
        self.assertFalse(residual_conflict("0402211800", {"package_mass": Decimal("2501")}, DAY)[0])
        self.assertTrue(residual_conflict("0402211800", {}, DAY)[1])

    def test_numeric_codes_rejected_even_if_in_shortlist(self):
        code = "8536411000"
        result = validate_model_result({"tnved_code": code}, DAY, {code}, {"current": Decimal("2.001")})
        self.assertEqual(result["tnved_code"], "-")
        self.assertIn("противоречит", result["reasoning"])
        self.assertEqual(validate_model_result({"tnved_code": code}, DAY, {code}, {})["tnved_code"], "-")
        self.assertEqual(validate_model_result({"tnved_code": code}, DAY, {code}, {"current": Decimal("2")})["tnved_code"], code)

    def test_generator_power_boundaries(self):
        for value, expected in (("7,5", "8501613000"), ("7,501", "8501617000"), ("75", "8501617000"),
                                ("75,001", "8501620000"), ("375", "8501620000"), ("750", "8501630000"),
                                ("751", "8501640000")):
            with self.subTest(value=value):
                choices = catalog_candidates({"description": f"Генератор переменного тока, номинальная выходная мощность {value} кВА"}, DAY)
                self.assertEqual([row["code"] for row in choices], [expected])

    def test_relay_requires_voltage_and_current_conditionally(self):
        for text, expected in (("Реле, напряжение 60 В, сила тока 2 А", "8536411000"),
                               ("Реле, напряжение 60 В, сила тока 2001 мА", "8536419000"),
                               ("Реле, напряжение 61 В", "8536490000")):
            with self.subTest(text=text):
                self.assertEqual([row["code"] for row in catalog_candidates({"description": text}, DAY)], [expected])
                self.assertEqual(rule_questions(text, []), [])
        self.assertEqual(len(rule_questions("Реле", [])), 2)

    def test_paper_grammage(self):
        for value, code in ((59, "4802551500"), (60, "4802552500"), (75, "4802553000"), (80, "4802559000")):
            description = f"Бумага немелованная для печати в рулонах, 100% химическая целлюлоза, поверхностная плотность {value} г/м²"
            self.assertEqual([row["code"] for row in catalog_candidates({"description": description}, DAY)], [code])

    def test_powdered_milk_fat_and_package_threshold(self):
        prefix = "Сухое молоко без добавления сахара и других подслащивающих веществ"
        for fat, mass, code in (
            ("1,5", "2,5", "0402101100"),
            ("1,51", "2,5", "0402211100"),
            ("27", "2,501", "0402211800"),
            ("27,01", "2,5", "0402219100"),
        ):
            description = f"{prefix}, содержание жира {fat}%, масса нетто одной первичной упаковки {mass} кг"
            self.assertEqual([row["code"] for row in catalog_candidates({"description": description}, DAY)], [code])
        self.assertEqual(len(rule_questions(prefix, [])), 2)

    def test_coffee_roast_caffeine_form_species(self):
        for description, code in (
            ("Кофе обжаренный с кофеином в зернах арабика", "0901210001"),
            ("Кофе обжаренный без кофеина молотый", "0901220009"),
            ("Кофе зеленый без кофеина робуста", "0901120002"),
        ):
            self.assertEqual([row["code"] for row in catalog_candidates({"description": description}, DAY)], [code])


class RuleFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="rule-test")
        self.factory = APIRequestFactory()

    def post(self, view, payload):
        request = self.factory.post("/", {**payload, "classification_date": DAY.isoformat()}, format="json")
        force_authenticate(request, user=self.user)
        return view(request)

    @patch("api.views.analysis.generate_questions", return_value=[])
    def test_numeric_question_and_unknown_answer(self, generate):
        description = "Генератор переменного тока"
        response = self.post(generate_questions_view, {"description": description})
        self.assertEqual(response.status_code, 200)
        question = numeric_question("apparent_power")
        self.assertIn(question, response.data["questions"])
        with patch("api.services.analysis.pipeline.run_models") as models:
            response = self.post(analyze_product_view, {
                "request_id": response.data["request_id"], "description": description,
                "answers": [{"question": question["question"], "answer": ""}],
            })
            self.assertEqual(response.data["final"]["recommended_code"], "Уточнить")
            models.assert_not_called()

    @patch("api.services.analysis.pipeline.make_final_decision", return_value={"recommended_code": "8501617000"})
    @patch("api.services.analysis.pipeline.run_models")
    def test_number_answer_filters_and_saves(self, models, decision):
        models.return_value = ({"tnved_code": "8501620000"}, *[{"tnved_code": "8501617000"} for _ in range(3)])
        product = ProductRequest.objects.create(user=self.user, description="Генератор переменного тока")
        response = self.post(analyze_product_view, {
            "request_id": product.pk, "description": product.description,
            "answers": [{"question": numeric_question("apparent_power")["question"], "answer": "75"}],
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["openai"]["tnved_code"], "-")
        self.assertEqual(response.data["final"]["recommended_code"], "8501617000")
        self.assertEqual(product.final.recommended_code, "8501617000")

    @patch("api.services.analysis.pipeline.run_models")
    def test_coffee_unknown_stops(self, models):
        product = ProductRequest.objects.create(user=self.user, description="Кофе")
        response = self.post(analyze_product_view, {"request_id": product.pk, "description": product.description})
        self.assertEqual(response.data["final"]["recommended_code"], "Уточнить")
        models.assert_not_called()
