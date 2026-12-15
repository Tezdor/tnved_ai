from unittest.mock import patch

import requests
from django.test import SimpleTestCase

from api.services.yandex_service import ask_yandex_gpt


class YandexRetryTests(SimpleTestCase):
    def test_timeout_retries_the_same_request_after_a_pause(self):
        with (
            patch("api.services.yandex_service.requests.post") as post,
            patch("api.services.yandex_service.time.sleep") as pause,
        ):
            post.return_value.json.return_value = {
                "result": {"alternatives": [{"message": {"text": '{"tnved_code":"6110113000"}'}}]},
            }
            post.side_effect = [requests.exceptions.ReadTimeout(), post.return_value]

            result = ask_yandex_gpt({"description": "Свитер"})

        self.assertEqual(result["tnved_code"], "6110113000")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[0], post.call_args_list[1])
        pause.assert_called_once_with(2)

    def test_second_timeout_is_returned_to_the_analysis_workflow(self):
        with (
            patch("api.services.yandex_service.requests.post", side_effect=requests.exceptions.Timeout) as post,
            patch("api.services.yandex_service.time.sleep") as pause,
        ):
            with self.assertRaises(requests.exceptions.Timeout):
                ask_yandex_gpt({"description": "Свитер"})

        self.assertEqual(post.call_count, 2)
        pause.assert_called_once_with(2)
