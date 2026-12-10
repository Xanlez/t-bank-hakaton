import unittest
from unittest.mock import patch

import requests

from backend.api.assistant import AssistantQuestion, ask_assistant
from backend.services.assistant import ChatUnavailable, ask_hades_chat


class CareerAssistantTest(unittest.TestCase):
    def test_sends_question_and_history_to_model_without_using_catalogs(self):
        history = [{"question": "Есть ли стажировки?", "reply": "Какая компания интересует?"}]
        with patch("backend.services.assistant.MODEL_BACKENDS", {"Hades-5.0.0": "http://hades.test"}), patch(
            "backend.services.assistant.requests.post"
        ) as post, patch("psycopg.connect", side_effect=AssertionError("chat must not query PostgreSQL")):
            post.return_value.json.return_value = {"choices": [{"message": {"content": "Расскажу про стажировки VK."}}]}
            reply = ask_hades_chat("В VK", history, model="Hades-5.0.0", mode="backend")
        self.assertEqual(reply, "Расскажу про стажировки VK.")
        self.assertEqual(post.call_args.args[0], "http://hades.test/v1/chat/completions")
        self.assertEqual(post.call_args.kwargs["json"]["messages"][1:], [
            {"role": "user", "content": "Есть ли стажировки?"},
            {"role": "assistant", "content": "Какая компания интересует?"},
            {"role": "user", "content": "В VK"},
        ])

    def test_webchat_receives_recent_replies_without_search(self):
        with patch("backend.services.assistant.HADES_WEB_CHAT_URL", "http://chat.test"), patch(
            "backend.services.assistant.requests.post"
        ) as post:
            post.return_value.json.return_value = {"reply": "Ответ Hades"}
            self.assertEqual(ask_hades_chat("А дальше?", [
                {"question": "Как поступить?", "reply": "Уточни вуз."},
            ], mode="webchat"), "Ответ Hades")
        payload = post.call_args.kwargs["json"]
        self.assertFalse(payload["use_search"])
        self.assertIn("Уточни вуз.", payload["message"])
        self.assertIn("А дальше?", payload["message"])

    def test_missing_model_address_reports_configuration(self):
        with patch("backend.services.assistant.MODEL_BACKENDS", {"Hades-5.0.0": None}):
            with self.assertRaisesRegex(ChatUnavailable, "HADES_500_URL"):
                ask_hades_chat("Привет", model="Hades-5.0.0", mode="backend")

    def test_connection_failure_does_not_fall_back_to_catalog(self):
        with patch("backend.services.assistant.MODEL_BACKENDS", {"Hades-5.0.0": "http://hades.test"}), patch(
            "backend.services.assistant.requests.post", side_effect=requests.Timeout
        ):
            with self.assertRaisesRegex(ChatUnavailable, "Hades не ответил"):
                ask_hades_chat("Привет", model="Hades-5.0.0", mode="backend")

    def test_api_passes_conversation_to_model(self):
        request = AssistantQuestion(question="А дальше?", history=[{"question": "Привет", "reply": "Привет!"}])
        with patch("backend.api.assistant.ask_hades_chat", return_value="Давай разберёмся.") as send:
            self.assertEqual(ask_assistant(request), {"message": "Давай разберёмся."})
        send.assert_called_once_with("А дальше?", [{"question": "Привет", "reply": "Привет!"}])
