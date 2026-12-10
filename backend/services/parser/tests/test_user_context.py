import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from backend.db.models import Account, Exam, Onboarding, ProfileDetails, UserOnboarding
from backend.services.assistant import ask_hades_chat
from backend.services.user_context import _format_route_progress, build_user_context


class UserContextTest(unittest.TestCase):
    def test_build_user_context_for_logged_in_account(self):
        account = Account(id=42, email="student@example.com", password_hash="x")
        details = ProfileDetails(
            account_id=42,
            display_name="Алиса",
            target_institutions=["МГУ", "СПбГУ"],
            programming_languages=["Python"],
        )
        typed = Onboarding(
            account_id=42,
            education="school_11",
            spo_specialty_code=None,
            city_code="msk",
            city_name="Москва",
            format="offline",
            relocation=False,
            paid_ok=False,
            weekly_time="6-10",
            goals=["admission_university"],
            deadline="summer",
            directions=["backend", "data_analysis"],
            skill_math=2,
            skill_algorithms=1,
            skill_programming=2,
            skill_english=1,
            exams_passed=True,
            age_group="under_18",
            consent_processing=True,
            consent_parent=True,
            consent_version="v1",
        )
        user_ob = UserOnboarding(
            account_id=42,
            answers={},
            route_plan={"routes": [{"title": "Поступление на ВМК МГУ"}]},
        )
        exams = [Exam(account_id=42, exam_type="ege", subject="математика", score=88)]

        db = MagicMock()
        db.get.side_effect = lambda model, key: {
            ProfileDetails: details,
            Onboarding: typed,
            UserOnboarding: user_ob,
        }.get(model)
        db.scalars.return_value.all.return_value = exams

        ctx = build_user_context(db, account=account)
        self.assertIn("Алиса", ctx)
        self.assertIn("11 класс", ctx)
        self.assertIn("Москва", ctx)
        self.assertIn("только бюджет", ctx)
        self.assertIn("ЕГЭ математика: 88", ctx)
        self.assertIn("МГУ, СПбГУ", ctx)
        self.assertIn("Поступление на ВМК МГУ", ctx)

    def test_selected_route_uses_first_unfinished_step(self):
        plan = {
            "routes": [
                {"id": "a", "title": "Поступление", "steps": [
                    {"title": "Выбрать программу"}, {"title": "Проверить экзамены"},
                ]},
                {"id": "b", "title": "Стажировка"},
            ],
            "progress_by_route": {"a": [0]},
        }
        summary = " ".join(_format_route_progress(plan))
        self.assertIn("Проверить экзамены", summary)
        self.assertNotIn("Выбрать программу", summary)
        self.assertNotIn("Стажировка", summary)
        plan["progress_by_route"]["a"].append(1)
        self.assertIn("Все шаги выполнены", " ".join(_format_route_progress(plan)))

    def test_build_user_context_for_temporary_onboarding(self):
        draft = SimpleNamespace(
            answers={
                "education": "school_10",
                "city": "Санкт-Петербург",
                "restrictions": {"online": True, "relocation": True, "budget": 0, "weekly_time": "3-5"},
                "preparation": "basics",
                "direction": {"mode": "known", "targets": ["admission", "practice"], "text": "Хочу в IT"},
            },
            route_plan={"routes": [{"title": "Трек 1"}]},
        )
        db = MagicMock()
        with patch("backend.services.user_context.find_draft", return_value=draft):
            ctx = build_user_context(db, onboarding_token="tok")
        self.assertIn("10 класс", ctx)
        self.assertIn("Санкт-Петербург, готов к переезду", ctx)
        self.assertIn("онлайн подходит", ctx)
        self.assertIn("только бюджет", ctx)
        self.assertIn("Хочу в IT", ctx)
        self.assertIn("Трек 1", ctx)

    def test_ask_hades_chat_prepends_user_context_to_system_message(self):
        with patch("backend.services.assistant.MODEL_BACKENDS", {"Hades-5.0.0": "http://hades.test"}), patch(
            "backend.services.assistant.requests.post"
        ) as post:
            post.return_value.json.return_value = {"choices": [{"message": {"content": "Совет для 11 класса."}}]}
            reply = ask_hades_chat(
                "Что делать дальше?",
                model="Hades-5.0.0",
                mode="backend",
                user_context="Данные о пользователе:\n- Образование: 11 класс",
            )
        self.assertEqual(reply, "Совет для 11 класса.")
        system_msg = post.call_args.kwargs["json"]["messages"][0]["content"]
        self.assertIn("Данные о пользователе:", system_msg)
        self.assertIn("11 класс", system_msg)
