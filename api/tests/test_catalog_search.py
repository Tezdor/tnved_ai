from datetime import date

from django.test import SimpleTestCase

from api.services.analysis.catalog import check_proposed_code

from api.services.catalog_search import catalog_candidates
from api.services.garment_details import WEIGHT_QUESTION, WEIGHT_OPTIONS, add_weight_question


class CatalogSearchTests(SimpleTestCase):
    day = date(2026, 12, 10)

    def codes(self, description, **data):
        return [r["code"] for r in catalog_candidates(
            {"description": description, **data}, self.day
        )]

    def test_knitted_cotton_shirt_excludes_woven_apparel(self):
        codes = self.codes("Футболка с короткими рукавами, трикотажная, 100% хлопок")
        self.assertEqual(codes[0], "6109100000")
        self.assertTrue(all(code.startswith("6109") for code in codes))

    def test_woven_shirt_excludes_knitted_apparel(self):
        codes = self.codes("Мужская хлопковая рубашка, тканая, с воротником и пуговицами")
        self.assertIn("6205200000", codes)
        self.assertTrue(all(code.startswith("62") for code in codes))

    def test_answer_can_specify_construction(self):
        codes = self.codes("Футболка, 100% хлопок", answers=[{"answer": "Трикотажная"}])
        self.assertIn("6109100000", codes)
        self.assertTrue(all(code.startswith("61") for code in codes))

    def test_conflicting_construction_keeps_both_groups(self):
        codes = self.codes("Трикотажная хлопковая рубашка", answers=[{"answer": "Тканая"}])
        self.assertTrue(any(code.startswith("61") for code in codes))
        self.assertTrue(any(code.startswith("62") for code in codes))

    def test_optical_cable_preserves_non_apparel_candidates(self):
        codes = self.codes("Волоконно-оптический кабель связи, волокна с индивидуальными оболочками")
        self.assertIn("8544700000", codes)

    def test_optical_cable_code_changes_on_december_27(self):
        old_code = "8544700000"
        new_codes = ("8544700001", "8544700009")
        before = date(2026, 12, 26)
        after = date(2026, 12, 27)
        self.assertEqual(check_proposed_code(old_code, before), (old_code, None))
        self.assertIsNone(check_proposed_code(old_code, after)[0])
        for code in new_codes:
            self.assertIsNone(check_proposed_code(code, before)[0])
            self.assertEqual(check_proposed_code(code, after), (code, None))
        candidates = catalog_candidates({
            "description": "Волоконно-оптический кабель связи, волокна с индивидуальными оболочками",
        }, after)
        codes = {candidate["code"] for candidate in candidates}
        self.assertTrue(set(new_codes).issubset(codes))
        self.assertNotIn(old_code, codes)

    def test_face_toner_prioritizes_skin_care_code_from_description(self):
        codes = self.codes("Артикул Маркета\n102946092513\nБренд\nINDIAN HEART\n"
                           "Средство\nтоник\nОбласть нанесения\nлицо, шея")
        self.assertEqual(codes[0], "3304990000")

    def test_sweater_weight_question_and_cutoff(self):
        description = "Мужской вязаный свитер, 100% овечья шерсть."
        self.assertEqual(add_weight_question([], description)[0]["question"], WEIGHT_QUESTION)
        self.assertEqual(add_weight_question([], description + " Масса изделия 0,6 кг."), [])
        self.assertEqual(add_weight_question([], "Акриловый свитер, 20% шерсти."), [])
        self.assertEqual(add_weight_question([], "Футболка из хлопка."), [])
        for answer, expected in zip(WEIGHT_OPTIONS[:2], ("6110113000", "6110111000")):
            codes = self.codes(description, answers=[{"question": WEIGHT_QUESTION, "answer": answer}])
            self.assertIn(expected, codes)
            self.assertEqual("6110111000" in codes, answer == WEIGHT_OPTIONS[1])
            self.assertTrue(all(code.startswith("611011") for code in codes))
