import uuid

from contextlib import ExitStack
from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from rest_framework.test import APIRequestFactory, force_authenticate

from api.models import ProductRequest, ModelResult, FinalResult
from api.views.analysis import analyze_product_view


class AnalysisRecoveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="recovery-test")
        self.product = ProductRequest.objects.create(
            user=self.user,
            description="Тестовый товар"
        )
        self.factory = APIRequestFactory()

        self.patches = ExitStack()
        self.addCleanup(self.patches.close)

        model_result = {
            "tnved_code": "0101 21 000 0",
            "title": "Тест",
            "confidence": 80,
            "reasoning": "Тестовое обоснование"
        }

        self.model_mocks = []

        for name in (
            "analyze_tnved",
            "ask_deepseek",
            "ask_gigachat",
            "ask_yandex_gpt",
        ):
            mocked = self.patches.enter_context(
                patch(
                    f"api.services.analysis.pipeline.{name}",
                    side_effect=lambda *args, **kwargs: model_result.copy()
                )
            )
            self.model_mocks.append(mocked)

        self.final_data = {
            "recommended_code": "0101210000",
            "confidence": 80,
            "supported_by": ["openai"],
            "reasoning": "Тестовый итог"
        }

        self.final_mock = self.patches.enter_context(
            patch(
                "api.services.analysis.pipeline.make_final_decision",
                side_effect=lambda *args, **kwargs: self.final_data.copy()
            )
        )

    def analyze(self, classification_date="2026-12-10", description="Живая чистопородная племенная лошадь"):
        request = self.factory.post(
            "/api/analyze-product/",
            {
                "request_id": self.product.id,
                **({"classification_date": classification_date} if classification_date is not None else {}),
                "description": description,
                "answers": [],
                "vision_data": None
            },
            format="json"
        )
        force_authenticate(request, user=self.user)
        return analyze_product_view(request)

    def lock(self, minutes):
        self.product.analysis_in_progress = True
        self.product.analysis_started_at = (
            timezone.now() - timedelta(minutes=minutes)
        )
        self.product.analysis_run_id = uuid.uuid4()
        self.product.save()

    def test_automatic_classification_date_after_december_15(self):
        with patch("api.services.analysis.catalog.timezone.localdate", return_value=date(2026, 12, 28)):
            response = self.analyze(classification_date=None)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["final"]["classification_date"], "2026-12-28")
        self.assertEqual(response.data["final"]["recommended_code"], "0101210000")

    def test_new_analysis(self):
        response = self.analyze()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["final"]["recommended_code"], "0101210000")
        self.assertEqual(response.data["final"]["classification_date"], "2026-12-10")
        self.assertEqual(response.data["openai"]["tnved_code"], "0101210000")
        self.assertEqual(self.product.results.count(), 4)
        self.assertTrue(
            FinalResult.objects.filter(request=self.product).exists()
        )

        self.product.refresh_from_db()
        self.assertFalse(self.product.analysis_in_progress)
        self.assertIsNone(self.product.analysis_started_at)
        self.assertIsNone(self.product.analysis_run_id)

    def test_catalog_filters_candidates_and_final_choice(self):
        codes = ("1234567890", "8112924100", "0101", "0101 21 000 0")
        for mocked, code in zip(self.model_mocks, codes):
            mocked.side_effect = None
            mocked.return_value = {"tnved_code": code, "confidence": 80}
        self.final_data["recommended_code"] = "8112924100"

        response = self.analyze()

        self.assertEqual(response.status_code, 200)
        for result in self.final_mock.call_args.args[:3]:
            self.assertEqual(result["tnved_code"], "-")
        self.assertEqual(response.data["yandex"]["tnved_code"], "0101210000")
        self.assertEqual(self.product.final.recommended_code, "Уточнить")
        self.assertEqual(self.product.results.filter(tnved_code="-").count(), 3)

    def test_code_valid_on_last_day_before_exclusion(self):
        for mocked in self.model_mocks:
            mocked.side_effect = None
            mocked.return_value = {"tnved_code": "8112 92 410 0", "confidence": 80}
        self.final_data["recommended_code"] = "8112924100"

        response = self.analyze("2026-10-07", "Ниобий (колумбий) необработанный")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["final"]["recommended_code"], "8112924100")

    def test_existing_code_outside_product_shortlist_is_rejected(self):
        codes = ("6109100000", "6109100000", "6109100000", "0101210000")
        for mocked, code in zip(self.model_mocks, codes):
            mocked.side_effect = None
            mocked.return_value = {"tnved_code": code, "confidence": 80}

        response = self.analyze()

        self.assertEqual(response.status_code, 200)
        self.assertIn("списке кандидатов", response.data["openai"]["reasoning"])
        self.assertEqual(response.data["openai"]["tnved_code"], "-")
        self.assertEqual(response.data["final"]["recommended_code"], "0101210000")

    def test_no_active_candidate_skips_final_model(self):
        for mocked in self.model_mocks:
            mocked.side_effect = None
            mocked.return_value = {"tnved_code": "8112924100", "confidence": 80}

        response = self.analyze("2026-10-08")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["final"]["recommended_code"], "Уточнить")
        self.final_mock.assert_not_called()

    def test_sweater_without_weight_does_not_get_a_code(self):
        response = self.analyze(description="Мужской вязаный свитер, 100% овечья шерсть.")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["final"]["recommended_code"], "Уточнить")
        self.assertIn("600 г", response.data["final"]["reasoning"])
        for mocked in self.model_mocks:
            mocked.assert_not_called()

    def test_analysis_uses_current_date_when_date_is_omitted(self):
        with patch("api.services.analysis.catalog.timezone.localdate", return_value=date(2026, 12, 15)):
            response = self.analyze(classification_date=None)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["final"]["classification_date"], "2026-12-15")
        self.assertEqual(self.product.final.recommended_code, "0101210000")

    def test_date_beyond_catalog_coverage_is_rejected(self):
        response = self.analyze("2027-01-01")

        self.assertEqual(response.status_code, 400)
        for mocked in self.model_mocks:
            mocked.assert_not_called()

    def test_active_analysis_is_rejected(self):
        self.lock(minutes=1)
        previous_run_id = self.product.analysis_run_id

        response = self.analyze()

        self.assertEqual(response.status_code, 409)

        for mocked in self.model_mocks:
            mocked.assert_not_called()

        self.product.refresh_from_db()
        self.assertTrue(self.product.analysis_in_progress)
        self.assertEqual(self.product.analysis_run_id, previous_run_id)

    def test_expired_analysis_can_restart(self):
        self.lock(minutes=20)

        ModelResult.objects.create(
            request=self.product,
            model_name="old",
            tnved_code="-",
            title="Частичный ответ",
            confidence=0,
            reasoning=""
        )

        response = self.analyze()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.product.results.count(), 4)
        self.assertFalse(
            self.product.results.filter(model_name="old").exists()
        )

    def test_old_attempt_cannot_save_or_unlock_new_attempt(self):
        new_run_id = uuid.uuid4()

        def replace_attempt(*args, **kwargs):
            ProductRequest.objects.filter(id=self.product.id).update(
                analysis_run_id=new_run_id,
                analysis_started_at=timezone.now(),
                analysis_in_progress=True
            )
            return self.final_data.copy()

        self.final_mock.side_effect = replace_attempt

        response = self.analyze()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.product.results.count(), 0)
        self.assertFalse(
            FinalResult.objects.filter(request=self.product).exists()
        )

        self.product.refresh_from_db()
        self.assertTrue(self.product.analysis_in_progress)
        self.assertEqual(self.product.analysis_run_id, new_run_id)

    def test_failed_save_rolls_back_model_results(self):
        with patch(
            "api.services.analysis.pipeline.FinalResult.objects.create",
            side_effect=RuntimeError("Тестовая ошибка сохранения")
        ):
            response = self.analyze()

        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.product.results.count(), 0)

        self.product.refresh_from_db()
        self.assertFalse(self.product.analysis_in_progress)
