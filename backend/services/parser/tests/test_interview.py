import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import HTTPException

from backend.api.interview import CompletedInterview, Interview, follow_up, recommendations
from backend.services.assistant import ChatUnavailable


class InterviewTest(unittest.TestCase):
    def setUp(self):
        self.db = Mock()
        self.db.get.return_value.answers = {
            "city": "Москва", "education": "school_11", "restrictions": {"relocation": False},
            "direction": {"mode": "known", "text": "Аналитика данных"},
        }
        self.request = SimpleNamespace(cookies={})
        self.account = SimpleNamespace(id=1)

    def test_follow_up_uses_focus_and_falls_back_when_model_unavailable(self):
        with patch("backend.api.interview.ask_hades_chat", side_effect=ChatUnavailable()) as ask:
            reply = follow_up(Interview(kind="university", focus="SQL"), self.request, self.account, self.db)
        self.assertIn("Аналитика данных", ask.call_args.args[0])
        self.assertIn("SQL", ask.call_args.args[0])
        self.assertTrue(reply["question"].endswith("?"))

    def test_results_use_current_profile_and_both_answers(self):
        answers = CompletedInterview(kind="internship", focus="аналитика", detail="SQL", preference="remote")
        records = [{"organization": "Лаборатория", "title": "Стажёр-аналитик"}]
        with patch("backend.api.interview.find_internships", return_value=records) as search:
            result = recommendations(answers, self.request, self.account, self.db)
        search.assert_called_once_with("аналитика", "SQL", "Москва", False, "remote")
        self.assertEqual(result, {"items": records})

    def test_guest_requires_cookie_for_requested_draft(self):
        answers = CompletedInterview(kind="university", focus="аналитика", detail="SQL", onboarding_id=uuid4())
        with self.assertRaises(HTTPException) as raised:
            recommendations(answers, self.request, None, self.db)
        self.assertEqual(raised.exception.status_code, 410)
