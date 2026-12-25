from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate
from api.views.analysis import analyze_product_view, generate_questions_view
from api.views.history import history_view
from api.services.analysis.line_units import detect


class UnitTests(TestCase):
    text = ("Линия розлива: депаллетизатор, розлив Barifill Canto, этикетировщик, "
            "рентгеновский инспектор, упаковщик и CIP.")

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="line-control")

    def call(self, view, **data):
        f = APIRequestFactory()
        request = f.post("/", data, format="json") if data else f.get("/")
        force_authenticate(request, self.user)
        res = view(request)
        self.assertEqual(res.status_code, 200)
        return res.data

    def start(self):
        q = self.call(generate_questions_view, description=self.text)
        self.assertEqual(len(q["questions"]), 4)
        return dict(request_id=q["request_id"], description=self.text,
                    answers=[dict(question=v["question"], answer="Да") for v in q["questions"]])

    def test_boundary_rate(self):
        for speed, expected in (("29 999", "8422300008"), ("30 000", "")):
            rows = detect(self.text + " Производительность " + speed + " бутылок в час.")
            self.assertEqual(rows[1][1], expected)
            self.assertEqual(rows[2][1], expected)

    def test_not_a_line(self):
        for prefix in ("Запасная часть для ", "Моноблок ", "Линия без ", "Линия одежды "):
            self.assertFalse(detect(prefix + self.text))

    @patch("api.services.analysis.pipeline.run_models")
    def test_unknown(self, run):
        payload = self.start()
        payload["answers"][0]["answer"] = "Не знаю"
        self.assertEqual(self.call(analyze_product_view, **payload)["final"]["recommended_code"], "Уточнить")
        run.assert_not_called()

    @patch("api.services.analysis.pipeline.run_models")
    def test_retry_history(self, run):
        payload = self.start()
        run.return_value = (dict(_unavailable=True),) * 4
        self.assertEqual(self.call(analyze_product_view, **payload)["final"]["recommended_code"], "")
        run.side_effect = lambda data: (dict(tnved_code=data["catalog_candidates"][0]["code"]),) * 3 + (dict(tnved_code="6109100000"),)
        final = self.call(analyze_product_view, request_id=payload["request_id"], retry=True)["final"]
        rows = final["components"]
        self.assertEqual([x["code"] for x in rows], ["Уточнить", "8422300008", "8422300008",
                                                     "9022190000", "Уточнить", "Уточнить"])
        self.assertEqual(rows[1]["models"]["yandex"], "-")
        history = self.call(history_view)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["final"]["components"], rows)
