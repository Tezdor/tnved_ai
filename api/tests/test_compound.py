from datetime import date
from django.test import SimpleTestCase
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIRequestFactory, force_authenticate
from unittest.mock import patch
from api.models import ProductRequest
from api.views.analysis import analyze_product_view, generate_questions_view
from api.services.analysis import compound_rules as r
from api.services.analysis.complex_product_rules import decision
from api.services.catalog_search import catalog_candidates

DAY = date(2026,12,21)


def options(*pairs):
    return [{"question": p, "answer": a} for p, a in pairs]


class CompoundChecks(SimpleTestCase):
    def codes(self, text, *pairs):
        return {row['code'] for row in catalog_candidates({"description":text,"answers":options(*pairs)}, DAY)}

    def test_tools(self):
        text = "Набор ручных инструментов, плоскогубцы и гаечные ключи"
        self.assertEqual(self.codes(text,(r.RETAIL,r.YES),(r.TOOLS,r.YES)), {"8206000000"})
        for value in (r.NO, r.UNKNOWN):
            self.assertFalse(self.codes(text,(r.RETAIL,value),(r.TOOLS,r.YES)))
        self.assertFalse(self.codes("Набор отверток", (r.RETAIL,r.YES),(r.TOOLS,r.YES)))

    def test_meal_kit(self):
        text = "Набор для приготовления спагетти, сыр и томатный соус"
        for kind, code in zip(r.KINDS,("1902110000","1902191000","1902199000")):
            self.assertEqual(self.codes(text, (r.RETAIL,r.YES),(r.COMMON,r.YES),(r.PASTA_SET,r.YES),
                                        (r.PASTA_KIND, kind)), {code})
        self.assertFalse(self.codes(text, (r.RETAIL,r.NO)))

    def test_spices(self):
        for name, result in (("черный перец, белый перец","0904120000"),("корица, гвоздика","0910919000")):
            self.assertEqual(self.codes("Смесь пряностей: "+name,(r.SPICE,r.YES),(r.GRIND,r.YES)),{result})
        self.assertEqual(self.codes("Смесь пряностей: корица, кориандр",(r.SPICE,r.YES),(r.GRIND,r.NO)),{"0910911000"})
        self.assertFalse(self.codes("Смесь пряностей: соль, корица, имбирь",(r.SPICE,r.YES),(r.GRIND,r.YES)))

    def test_mass(self):
        for a,b,code in (("10","60","1902209900"), ("10,01","59,99","1902201000")):
            text=f"Равиоли. Состав всего изделия: рыба 10%, креветки {a}%, мука {b}%, вода 20%"
            self.assertEqual(self.codes(text,(r.COOKED,r.NO)),{code})
        self.assertFalse(self.codes("Пельмени, состав начинки: мясо 80%, лук 20%"))
        self.assertFalse(self.codes("Равиоли, состав всего изделия: рыба 60%, вода 45%"))
        self.assertFalse(self.codes("Равиоли", (r.FISH,r.YES),(r.MEAT,r.YES)))
        self.assertEqual(self.codes("Пельмени, состав всего изделия: свинина 12%, говядина 13%, мука 50%, вода 25%"),{"1902203000"})

    def test_special(self):
        for text, prompt, answer, expected in (
            ("Маникюрный набор",r.NAILS,r.YES,"8214200000"),
            ("Аптечка первой помощи",r.FIRST_AID,r.YES,"3006500000"),
            ("Суп с курицей 30%",r.SOUP,r.YES,"2104100000"),
            ("Средство для контактных линз",r.LENSES,r.LENS_OPTIONS[0],"3307900001"),
            ("Средство для контактных линз",r.LENSES,r.LENS_OPTIONS[1],"3307900002"),
        ):
            self.assertTrue(decision(text,[],DAY)[1])
            self.assertEqual(self.codes(text,(prompt,answer)),{expected})
            self.assertFalse(self.codes(text,(prompt,r.UNKNOWN)))

    def test_unrelated(self):
        self.assertIsNone(r.compound_decision("Футболка, набор цветов", []))
        self.assertIsNone(r.compound_decision("Игрушечный набор инструментов", []))
        self.assertIsNone(r.compound_decision("Сумка для набора инструментов", []))


class CompoundFlow(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="check-set")

    def post(self, view, data):
        request = APIRequestFactory().post("/", data, format="json")
        force_authenticate(request, self.user)
        return view(request).data

    @patch("api.services.analysis.pipeline.run_models")
    @patch("api.views.analysis.generate_questions", return_value=[])
    def test_incomplete_kit(self, generate, models):
        text = "Набор инструментов: гаечные ключи, плоскогубцы"
        questions = self.post(generate_questions_view, {"description":text})
        data = self.post(analyze_product_view, {"description":text, "request_id":questions["request_id"],
                         "answers":options((r.RETAIL, r.UNKNOWN),(r.TOOLS, r.YES))})
        models.assert_not_called()
        self.assertEqual(data["final"]["recommended_code"], "Уточнить")
        self.assertEqual(ProductRequest.objects.get(pk=questions["request_id"]).final.recommended_code,"Уточнить")

    @patch("api.services.analysis.pipeline.run_models")
    @patch("api.views.analysis.generate_questions", return_value=[{"question":"Содержит ли смесь добавки?"}])
    def test_wrong_code_unanimous(self, generate, models):
        models.return_value = tuple({"tnved_code":"2103909009"} for _ in range(4))
        text = "Смесь пряностей: корица, имбирь"
        questions = self.post(generate_questions_view, {"description":text})
        self.assertEqual([q["question"] for q in questions["questions"]], [r.SPICE, r.GRIND])
        data = self.post(analyze_product_view, {"description":text, "request_id":questions["request_id"],
                         "answers":options((r.SPICE, r.YES),(r.GRIND, r.YES))})
        models.assert_called_once()
        self.assertEqual(data["final"]["recommended_code"], "Уточнить")
        self.assertEqual(data["openai"]["tnved_code"], "-")
