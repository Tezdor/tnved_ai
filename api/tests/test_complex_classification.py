from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate
from api.models import ProductRequest
from api.services.analysis.categorical_rules import categorical_conditions, categorical_facts, categorical_status, question
from api.services.analysis.complex_product_rules import decision, AIR_CONDITIONER, HANDBAG
from api.services.analysis.legal_requirements import documentary_requirements, document_question, CONFIRMED, ABSENT
from api.services.analysis.pipeline import validate_model_result
from api.services.catalog_search import catalog_candidates
from api.views.analysis import generate_questions_view, analyze_product_view

DAY = date(2026, 12, 18)


class ComplexRulesTests(SimpleTestCase):
    def test_exact_categorical_leaf_and_residual(self):
        code = "6406201000"
        facts = {"material": "Пластмасса"}
        self.assertIn(code, categorical_conditions())
        self.assertTrue(categorical_status(code, facts, DAY)[0])
        self.assertIsNone(categorical_status("6406209000", facts, DAY)[0])
        self.assertEqual(validate_model_result({"tnved_code": code}, DAY, {code}, categories=facts)["tnved_code"], "-")

    def test_material_uses_outer_surface(self):
        for text, expected in (
            ("Дамская сумка, лицевая поверхность из текстиля, подкладка из кожи", "4202229000"),
            ("Дамская сумка, лицевая поверхность из натуральной кожи", "4202210000"),
            ("Подошва для обуви из резины", "6406201000"),
            ("Парик из человеческого волоса", "6704200000"),
        ):
            self.assertEqual([r["code"] for r in catalog_candidates({"description": text}, DAY)], [expected])

    def test_mixed_textile_known_main_fabric(self):
        for cotton, chemical, code in ((60, 40, "6109100000"), (49, 51, "6109902000"), (50, 50, "6109902000")):
            text = f"Футболка трикотажная, одно полотно, {cotton}% хлопок, {chemical}% химические нити"
            self.assertEqual([r["code"] for r in catalog_candidates({"description": text}, DAY)], [code])

    def test_complete_and_partial_air_conditioner(self):
        for text, code in (
            ("Кондиционер моноблок", "8415101000"),
            ("Кондиционер сплит-система, оба блока", "8415109000"),
            ("Кондиционер, отдельно внутренний блок", "8415900009"),
        ):
            self.assertEqual([r["code"] for r in catalog_candidates({"description": text}, DAY)], [code])

    def test_document_gate(self):
        code = "8511300002"
        self.assertEqual(documentary_requirements()[code], 5)
        for facts in ({}, {document_question(5, code): ABSENT}):
            self.assertEqual(validate_model_result({"tnved_code": code}, DAY, {code}, documents=facts)["tnved_code"], "-")
        self.assertEqual(validate_model_result({"tnved_code": code}, DAY, {code}, documents={document_question(5, code): CONFIRMED})["tnved_code"], code)

    def test_origin_and_exclusion(self):
        for text, code in (
            ("Экстракт желез для органотерапии человеческого происхождения", "3001201000"),
            ("Экстракт желез для органотерапии животного происхождения", "3001209000"),
            ("Зубная нить в индивидуальной упаковке для розничной продажи", "3306200000"),
            ("Свежий картофель семенной", "0701100000"),
            ("Электрический водонагреватель проточный", "8516101100"),
        ):
            self.assertEqual([r["code"] for r in catalog_candidates({"description": text}, DAY)], [code])
        self.assertTrue(decision("Зубная нить", [], DAY)[1])

    def test_cable_date_and_construction(self):
        text = "Волоконно-оптический кабель"
        self.assertFalse(decision(text, [], DAY)[1])
        after = date(2026, 12, 27)
        self.assertTrue(decision(text, [], after)[1])
        self.assertEqual(decision(text + ", встроен в фазный провод", [], after)[0], {"8544700001"})


class ComplexFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="complex-control")
        self.factory = APIRequestFactory()

    def post(self, view, payload):
        request = self.factory.post("/", {**payload, "classification_date": DAY.isoformat()}, format="json")
        force_authenticate(request, user=self.user)
        return view(request)

    @patch("api.views.analysis.generate_questions", return_value=[])
    def test_unknown_bag_surface_stops_analysis(self, generate):
        response = self.post(generate_questions_view, {"description": "Дамская сумка"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(HANDBAG.prompt, [q["question"] for q in response.data["questions"]])
        with patch("api.services.analysis.pipeline.run_models") as models:
            response = self.post(analyze_product_view, {"request_id": response.data["request_id"],
                "description": "Дамская сумка", "answers": [{"question": HANDBAG.prompt, "answer": "Не знаю"}]})
            self.assertEqual(response.data["final"]["recommended_code"], "Уточнить")
            models.assert_not_called()

    @patch("api.services.analysis.pipeline.make_final_decision", return_value={"recommended_code": "8415900009"})
    @patch("api.services.analysis.pipeline.run_models")
    def test_model_cannot_use_complete_air_conditioner_code_for_part(self, models, decision_mock):
        models.return_value = ({"tnved_code": "8415109000"}, *[{"tnved_code": "8415900009"} for _ in range(3)])
        product = ProductRequest.objects.create(user=self.user, description="Кондиционер")
        response = self.post(analyze_product_view, {"request_id": product.pk, "description": product.description,
            "answers": [{"question": AIR_CONDITIONER.prompt, "answer": AIR_CONDITIONER.alternatives[2][0]}]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["openai"]["tnved_code"], "-")
        self.assertEqual(response.data["final"]["recommended_code"], "8415900009")
        self.assertEqual(product.final.recommended_code, "8415900009")


class AdditionalRulesTests(SimpleTestCase):
    def test_confirmations_not_transferable(self):
        from api.services.analysis.legal_requirements import document_answers, documentary_status
        facts = document_answers([{"question": document_question(5, "8511300002"), "answer": CONFIRMED}])
        self.assertEqual(documentary_status("8511300002", facts), (None, None))
        self.assertEqual(documentary_status("3917290001", facts), (None, 5))

    def test_two_levels(self):
        from api.services.analysis.categorical_rules import evaluate_categories
        code = "0204507900"
        self.assertEqual(set(evaluate_categories(code, {}, DAY)[1]), {"bone", "frozen"})
        for text, expected in (("Замороженная козлятина без костей", code),
                               ("Замороженная козлятина на кости", "-"),
                               ("Свежая козлятина без костей", "-"), ("Козлятина без костей", "-")):
            result = validate_model_result({"tnved_code": code}, DAY, {code}, categories=categorical_facts(text, []))
            self.assertEqual(result["tnved_code"], expected)

    def test_narrower_material(self):
        self.assertEqual(categorical_status("6406209000", {"material": "Полипропилен"}, DAY), (None, None))

    def test_no_guessing_mixtures(self):
        for text in ("60% хлопок, 40% химические нити", "одно полотно 50% хлопок 55% химические нити"):
            self.assertTrue(decision("Футболка трикотажная, " + text, [], DAY)[1])

    def test_cable_negation(self):
        self.assertEqual(decision("Оптоволоконный кабель не встроен в грозозащитный трос или фазный провод",
                                  [], date(2026, 12, 27)), ({"8544700009"}, []))

    def test_exclusion_routes(self):
        for text, code in (("Морская вода", "2501001000"), ("Мелок для бильярда", "9504200009"),
                           ("Искусственный графит", "3801100000"), ("Сухие активные пекарные дрожжи", "2102103100"),
                           ("Активированный древесный уголь", "3802100000"), ("Свечи для торта", "3406000000"),
                           ("Солодовый экстракт, содержание сухого экстракта 90%", "1901901100"),
                           ("Солодовый экстракт, содержание сухого экстракта 89,9%", "1901901900")):
            self.assertEqual([r["code"] for r in catalog_candidates({"description": text}, DAY)], [code], text)
        self.assertIsNone(decision("Свечи зажигания", [], DAY)[0])
        self.assertTrue(decision("Солодовый экстракт", [], DAY)[1])

    def test_vacuum_joint_limits(self):
        prefix = "Пылесос со встроенным электродвигателем"
        for watts, litres, code in ((1500,20,"8508110000"), (1501,20,"8508190001"), (1500,21,"8508190001"),
                                   (2000,30,"8508190001"), (2001,20,"8508190009"), (1300,31,"8508190009")):
            text = f"{prefix}, мощность {watts} Вт, объем пылесборника {litres} л"
            self.assertEqual([r["code"] for r in catalog_candidates({"description": text}, DAY)], [code], text)
        self.assertEqual(len(decision(prefix, [], DAY)[1]), 2)
        self.assertEqual(decision("Пылесос без встроенного электродвигателя", [], DAY), ({"8508600000"}, []))

    def test_deduplicate(self):
        from api.services.analysis.complex_product_rules import ask, merge_required
        self.assertEqual(merge_required([ask(HANDBAG)], [{"question":"Из какого материала изготовлена дамская сумка?"}]),
                         [ask(HANDBAG)])

    def test_all_chapters_have_active_rules_and_reject_conflicts(self):
        from api.services.analysis.categorical_rules import requirements, active, labels_inventory, FEATURES
        from api.services.analysis.branch_rules import BRANCHES
        from api.services.analysis.legal_requirements import documentary_status
        found = set()
        groups = set()
        for code in labels_inventory():
            if not active(code, DAY):
                continue
            rules = list(requirements(code, DAY))
            if rules or documentary_status(code, {})[1]:
                groups.add(code[:2])
            for key, value, residual in rules:
                if not key.startswith("branch:") or residual:
                    continue
                found.add(key)
                facts = {k: v for k, v, other in rules if not other}
                self.assertIsNone(categorical_status(code, facts, DAY)[0], code)
                facts[key] = "Нет" if value == "Да" else "Да"
                self.assertTrue(categorical_status(code, facts, DAY)[0], code)
                facts.pop(key)
                self.assertTrue(categorical_status(code, facts, DAY)[1], code)
        self.assertEqual({f"branch:{group}:{label}" for group, label, _ in BRANCHES} - found, set())
        self.assertEqual(groups, {f"{i:02}" for i in range(1,98) if i != 77})

    def test_breeding_status(self):
        for text, expected in (("Живая чистопородная племенная лошадь", "0101210000"),
                               ("Живая лошадь", "-"), ("Не чистопородная племенная лошадь", "-")):
            result = validate_model_result({"tnved_code":"0101210000"}, DAY, {"0101210000"},
                                           categories=categorical_facts(text, []))
            self.assertEqual(result["tnved_code"], expected)

    def test_rice_special_license(self):
        from api.services.analysis.complex_product_rules import RICE_RATIO, RICE_LICENSE
        text = "Рис длиннозерный полностью обрушенный пропаренный"
        answers = [{"question": RICE_RATIO.prompt, "answer": "3 или более"}]
        self.assertEqual(decision(text, answers, DAY)[1][0]["question"], RICE_LICENSE.prompt)
        for option, expected in zip(RICE_LICENSE.alternatives, ("1006306701","1006306709")):
            data = {"description": text, "answers": answers + [{"question":RICE_LICENSE.prompt,"answer":option[0]}]}
            self.assertEqual([r["code"] for r in catalog_candidates(data, DAY)], [expected])
        self.assertFalse(catalog_candidates({"description":"Рис длиннозерный"},DAY))

    def test_umbrella_and_pasta(self):
        from api.services.analysis.complex_product_rules import UMBRELLA, PASTA
        for text, feature in [("Зонт складной",UMBRELLA), ("Макаронные изделия без начинки",PASTA)]:
            for answer, expected, _ in feature.alternatives:
                data = {"description":text, "answers":[{"question":feature.prompt,"answer":answer}]}
                self.assertEqual({r["code"] for r in catalog_candidates(data, DAY)}, expected)

    def test_rice_unknown_and_contradiction(self):
        from api.services.analysis.complex_product_rules import RICE_RATIO, RICE_LICENSE
        text = "Рис длиннозерный полностью обрушенный пропаренный"
        answers = [{"question": RICE_RATIO.prompt,"answer":"3 или более"},
                   {"question": RICE_LICENSE.prompt,"answer":"Не знаю"}]
        self.assertTrue(decision(text,answers,DAY)[1])
        answers.append({"question":"Рис прошёл пропаривание?", "answer":"Нет"})
        self.assertEqual(decision(text,answers,DAY)[0],set())
