from datetime import date
from django.test import SimpleTestCase
from api.services.analysis import industrial_rules as r
from api.services.catalog_search import catalog_candidates
from api.services.analysis.complex_product_rules import decision
from api.services.analysis.legal_requirements import document_answers
from api.services.analysis.pipeline import validate_model_result
from api.services.bearing_details import TYPE_OPTIONS, TYPE_QUESTION, HOUSING_QUESTION, HOUSING_OPTIONS

DAY = date(2026,12,21)


def rows(pairs):
    return [{"question":q,"answer":a} for q,a in pairs]


class IndustrialTests(SimpleTestCase):
    def codes(self, text, *pairs):
        return {row["code"] for row in catalog_candidates({"description":text,"answers":rows(pairs)},DAY)}

    def test_bracket(self):
        text = "Название: Кронштейн для телевизора настенный наклонный, в комплекте крепёж и ключи"
        self.assertFalse(self.codes(text))
        self.assertEqual(self.codes(text,(r.BRACKET,r.YES)),{"8302500000"})
        self.assertFalse(self.codes("Кронштейн для телевизора потолочный",(r.BRACKET,r.YES)))
        self.assertFalse(self.codes("Кронштейн двигателя",(r.BRACKET,r.YES)))

    def test_machines(self):
        text="Насос погружной центробежный в разобранном виде"
        self.assertFalse(self.codes(text,(r.PUMP,r.YES),(r.STAGES,r.YES)))
        for answer,code in [(r.YES,"8413702100"),(r.NO,"8413702900")]:
            self.assertEqual(self.codes(text,(r.PUMP,r.YES),(r.STAGES,answer),(r.ASSEMBLY,r.YES)),{code})
        self.assertFalse(self.codes(text+" без двигателя",(r.PUMP,r.YES),(r.STAGES,r.YES),(r.ASSEMBLY,r.YES)))
        self.assertFalse(self.codes("Станок токарный разобранный",(r.LATHE,r.LATHES[0])))
        for answer,code in zip(r.LATHES,("8458190000","8458112000")):
            self.assertEqual(self.codes("Токарный станок в разобранном виде",(r.LATHE,answer),(r.ASSEMBLY,r.YES)),{code})

    def test_parts(self):
        for text, q, code in (("Корпус подшипника",r.HOUSING,"8483303209"),
                              ("Рабочее колесо насоса",r.DEDICATED,"8413910008")):
            self.assertEqual(self.codes(text,(q,r.YES),(r.PURPOSE,r.REGULAR)),{code})
            self.assertFalse(self.codes(text,(q,r.NO),(r.PURPOSE,r.REGULAR)))

    def test_fasteners(self):
        for name,code in (("Пружинная шайба","7318210009"),("Шайба обычная плоская","7318220008")):
            self.assertEqual(self.codes(name+" для насоса",(r.STEEL,r.YES),(r.PURPOSE,r.REGULAR)),{code})
        for value, code in (("799,99","7318158100"),("800","7318158900")):
            self.assertEqual(self.codes("Болт М10, предел прочности "+value+" МПа",(r.BOLT,r.YES)),{code})
        self.assertFalse(self.codes("Болт без головки",(r.BOLT,r.YES),(r.STRENGTH,r.LIMITS[1])))

    def test_ball(self):
        text="Стальной подшипник"
        common=((TYPE_QUESTION,TYPE_OPTIONS[0]),(HOUSING_QUESTION,HOUSING_OPTIONS[1]),(r.PURPOSE,r.REGULAR))
        self.assertFalse(self.codes(text,*common))
        for band,code in zip(r.BANDS,("8482101009","8482109001","8482109008")):
            self.assertEqual(self.codes(text,*common,(r.BALL,band)),{code})
        self.assertFalse(self.codes(text+", наружный диаметр 30 мм",*common,(r.BALL,r.BANDS[2])))

    def test_confirmation(self):
        code="7318220001"
        result={"tnved_code":code}
        self.assertEqual(validate_model_result(result,DAY,{code},documents={})["tnved_code"],"-")
        docs=document_answers(rows([(r.document_question(5,"8482101001"),r.CONFIRMED)]))
        self.assertEqual(validate_model_result({"tnved_code":code},DAY,{code},documents=docs)["tnved_code"],code)
