import os
from unittest.mock import Mock, patch
from uuid import uuid4

import requests
from django.test import SimpleTestCase, TestCase

from api.models import ProductRequest
from api.services.analysis.pipeline import run_and_save_analysis
from api.services.rate_client import lookup_duty


RATE_URL = "http://rates:8000/api/v1/rate"


class RateClientTests(SimpleTestCase):
    @patch.dict(os.environ, {"TNVED_RATE_URL": RATE_URL})
    @patch("api.services.rate_client.requests.post")
    def test_response_contract(self, post):
        code = "0123456789"
        for status, body, expected in (
            (200, '{"rate":0}', ("0%", "ok")),
            (200, '{"rate":7.5}', ("7.5%", "ok")),
            (404, "{}", ("", "not_found")),
            (409, "{}", ("", "not_scalar")),
            (422, "{}", ("", "unavailable")),
            (200, '{"rate":true}', ("", "unavailable")),
            (200, '{"rate":"7.5"}', ("", "unavailable")),
            (200, '{"rate":1e-100000}', ("", "unavailable")),
        ):
            with self.subTest(status=status, body=body):
                response = requests.Response()
                response.status_code = status
                response._content = body.encode()
                post.return_value = response
                self.assertEqual(lookup_duty(code), expected)
        post.assert_called_with(RATE_URL, json={"code": code}, timeout=(0.5, 1.0), allow_redirects=False)
        post.side_effect = requests.Timeout
        self.assertEqual(lookup_duty(code), ("", "unavailable"))

    @patch.dict(os.environ, {"TNVED_RATE_URL": ""})
    @patch("api.services.rate_client.requests.post")
    def test_disabled_and_invalid_codes_do_not_send_http(self, post):
        self.assertEqual(lookup_duty("0123456789"), ("", "disabled"))
        self.assertEqual(lookup_duty("123"), ("", "invalid_code"))
        post.assert_not_called()


class AnalysisDutyTests(TestCase):
    @patch.dict(os.environ, {"TNVED_RATE_URL": RATE_URL})
    @patch("api.services.analysis.pipeline.run_models", return_value=({}, {}, {}, {}))
    @patch("api.services.analysis.pipeline.make_final_decision")
    @patch("api.services.rate_client.requests.post")
    def test_saves_rate_or_keeps_classification_when_rate_service_times_out(
        self, post, decide, run_models
    ):
        decide.side_effect = lambda *args, **kwargs: {
            "recommended_code": "8471300000",
            "confidence": 80,
        }
        for fails, expected in ((False, "0%"), (True, "")):
            with self.subTest(fails=fails):
                run_id = uuid4()
                request = ProductRequest.objects.create(
                    description="Test item",
                    analysis_in_progress=True,
                    analysis_run_id=run_id,
                )
                post.return_value = Mock(status_code=200, **{"json.return_value": {"rate": 0}})
                post.side_effect = requests.Timeout if fails else None
                *_, final = run_and_save_analysis({}, request.id, run_id)
                request.refresh_from_db()
                self.assertEqual(final["duty"], expected)
                self.assertEqual(request.final.duty, expected)
                self.assertEqual(request.final.recommended_code, "8471300000")
                self.assertEqual(request.final.vat, "")
