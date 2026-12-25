from datetime import date
from unittest.mock import patch
from django.test import SimpleTestCase, TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIRequestFactory, force_authenticate
from api.models import ProductRequest
from api.services.analysis import production_rules as p
from api.services.catalog_search import catalog_candidates
from api.views.analysis import analyze_product_view, generate_questions_view

DAY = date(2026,12,21)


def codes(text, *pairs):
    answers = [{"question": key, "answer": value} for key,value in pairs]
    return {row["code"] for row in catalog_candidates({"description":text,"answers":answers},DAY)}


class ProductionTests(SimpleTestCase):
    def test_injection_limits(self):
        for force,volume,expected in [(22000,28200,"8477100001"),(22001,28200,"8477100009"),(22000,28201,"8477100009")]:
            text = f"Термопластавтомат, усилие смыкания {force} кН, объём впрыска {volume} см³"
            self.assertEqual(codes(text,(p.PLASTIC,p.YES)),{expected})
        self.assertFalse(codes("Термопластавтомат, усилие смыкания 22000 кН",(p.PLASTIC,p.YES)))

    def test_bottles(self):
        for n,code in [(29999,"8422300008"),(30000,"8422300003")]:
            self.assertEqual(codes(f"Машина розлива напитков, производительность {n} бутылок в час",
                                   (p.FILL,p.YES),(p.PRESSURE,p.YES)),{code})
        self.assertFalse(codes("Машина розлива для медицинской промышленности",(p.FILL,p.YES)))

    def test_cutting(self):
        for kind, answer, code in zip(("лазерной","плазменной","водоструйной"),p.CUTS,("8456110000","8456400000","8456500000")):
            self.assertEqual(codes(f"Станок {kind} резки металла",(p.CUT,answer)),{code})
        self.assertFalse(codes("Станок лазерной резки",(p.CUT,p.CUTS[1])))

    def test_combined(self):
        text = "Комбинированный станок лазерной резки и гибки"
        self.assertFalse(codes(text,(p.CUT,p.CUTS[0])))
        self.assertEqual(codes(text,(p.CUT,p.CUTS[0]),(p.MAIN,p.YES)),{"8456110000"})

    def test_functional_units(self):
        for text, feature, code in (("Линия производства спагетти",p.PASTA,"8438109000"),
                                    ("Пивоваренная линия",p.BREW,"8438400000"),
                                    ("Доильная установка",p.MILK,"8434100000")):
            self.assertFalse(codes(text,(feature,p.YES)))
            self.assertEqual(codes(text,(p.UNIT,p.YES),(feature,p.YES)),{code})
            self.assertFalse(codes(text+" в разобранном виде",(p.UNIT,p.YES),(feature,p.YES)))
            self.assertFalse(codes(text+" отдельными партиями",(p.UNIT,p.YES),(feature,p.YES),(p.ASSEMBLED,p.YES)))
            self.assertFalse(codes(text+", этикетировщик",(p.UNIT,p.YES),(feature,p.YES)))

    def test_conveyors(self):
        for kind,code in (("Роликовый","8428392000"),("Ленточный","8428330000"),("Ковшовый","8428320000")):
            self.assertEqual(codes(kind+" конвейер",(p.MINE,p.NO)),{code})
            self.assertEqual(codes(kind+" конвейер",(p.MINE,p.YES)),{"8428310000"})
        self.assertFalse(codes("Роликовый конвейер",(p.MINE,"Не знаю")))

    def test_auxiliary_equipment(self):
        self.assertFalse(codes("Пивоваренная линия с розливом и упаковкой", (p.UNIT,p.YES),(p.BREW,p.YES)))
        self.assertFalse(codes("Линия производства спагетти и упаковки", (p.UNIT,p.YES),(p.PASTA,p.YES)))
        for n,code in [(69,"8422400008"),(70,"8422400003")]:
            self.assertEqual(codes(f"Паллетообмотчик, {n} поддонов в час",(p.WRAP,p.YES)),{code})

    def test_transfer(self):
        for option,code in zip(p.MOVES,("8465101000","8465109000")):
            self.assertEqual(codes("Комбинированный деревообрабатывающий станок",(p.WOOD,p.YES),(p.TRANSFER,option)),{code})
        for option,code in zip(("С ЧПУ","Без ЧПУ"),("8457301000","8457309000")):
            self.assertEqual(codes("Агрегатный многопозиционный станок",(p.METAL,p.YES),(p.CNC,option)),{code})

    def test_industrial_filters(self):
        for option,code in zip(p.LIQUIDS,("8421210009","8421220000")):
            self.assertEqual(codes("Установка фильтрации",(p.FILTER,option)),{code})
        for option,code in zip((p.YES,p.NO),("8474100001","8474100009")):
            self.assertEqual(codes("Грохот для щебня",(p.MINERAL,p.YES),(p.TRACK,option)),{code})

    def test_welding(self):
        for method,code in zip(p.WELDS,("8515210000","8515310000")):
            self.assertEqual(codes("Сварочный аппарат",(p.WELD,method),(p.AUTO,p.YES)),{code})
            self.assertFalse(codes("Сварочный аппарат",(p.WELD,method),(p.AUTO,p.NO)))

    def test_avoid_false_positives(self):
        for text in ["Комплекс витаминов","Линия одежды","Насос для доильной установки","Ролик для конвейера",
                     "Деталь станка лазерной резки","Крем для лица, линия ухода"]:
            self.assertIsNone(p.production_decision(text,[]),text)


class ProductionFlow(TestCase):
    @patch("api.services.analysis.pipeline.run_models")
    def test_complex_line_no_guess(self, models):
        user=get_user_model().objects.create_user(username="line-test")
        def post(view,payload):
            req=APIRequestFactory().post("/",payload,format="json")
            force_authenticate(req,user)
            return view(req).data
        desc="Линия розлива: депаллетизатор, этикетировщик, упаковщик"
        q=post(generate_questions_view,{"description":desc})
        result=post(analyze_product_view,{"description":desc,"request_id":q["request_id"],"answers":[]})
        self.assertEqual(result["final"]["recommended_code"],"Уточнить")
        self.assertIn("Разделите",result["final"]["reasoning"])
        self.assertEqual(ProductRequest.objects.get(pk=q["request_id"]).final.recommended_code,"Уточнить")
        models.assert_not_called()
