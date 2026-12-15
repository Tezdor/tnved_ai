from unittest.mock import patch

import httpx
from django.test import SimpleTestCase

from api.services.deepseek_service import ask_deepseek


class DeepSeekRetryTests(SimpleTestCase):
    def test_retries_timeout_and_rate_limit_once(self):
        success = httpx.Response(200, json={
            "choices": [{"message": {"content": '{"tnved_code": "6110113000"}'}}],
        })
        for first_result in (httpx.ReadTimeout("too slow"), httpx.Response(429)):
            with self.subTest(first_result=first_result):
                with (
                    patch("api.services.deepseek_service.add_catalog_choices", side_effect=lambda prompt, _: prompt),
                    patch("api.services.deepseek_service.httpx.post", side_effect=[first_result, success]) as post,
                    patch("api.services.deepseek_service.time.sleep") as pause,
                ):
                    result = ask_deepseek({"description": "Свитер"})

                self.assertEqual(result["tnved_code"], "6110113000")
                self.assertEqual(post.call_count, 2)
                self.assertEqual(post.call_args_list[0], post.call_args_list[1])
                pause.assert_called_once_with(2)

    def test_stops_after_second_timeout(self):
        with (
            patch("api.services.deepseek_service.add_catalog_choices", side_effect=lambda prompt, _: prompt),
            patch("api.services.deepseek_service.httpx.post", side_effect=httpx.ReadTimeout("too slow")) as post,
            patch("api.services.deepseek_service.time.sleep") as pause,
        ):
            with self.assertRaises(httpx.ReadTimeout):
                ask_deepseek({"description": "Свитер"})

        self.assertEqual(post.call_count, 2)
        pause.assert_called_once_with(2)
