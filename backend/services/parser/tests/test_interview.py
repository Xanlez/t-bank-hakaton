import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import HTTPException

from backend.api.interview import (
    CompletedInterview,
    Interview,
    InterviewTurn,
    SummaryRequest,
    follow_up,
    interview_summary,
    recommendations,
)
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

    def test_follow_up_generates_dynamic_question_from_user_answers(self):
        turns = [
            InterviewTurn(
                question="Был ли у тебя опыт анализа данных?",
                answer="Да, писал бота на Python с pandas для парсинга цен",
            ),
        ]
        with patch(
            "backend.services.interview_agent._call_hades_messages",
            return_value="Какие метрики или визуализации ты строил в этом проекте с pandas?",
        ) as call_llm:
            reply = follow_up(
                Interview(kind="university", focus="Аналитика данных", strengths=["Работа с данными"], history=turns),
                self.request,
                self.account,
                self.db,
            )
        self.assertFalse(reply["done"])
        self.assertEqual(reply["question"], "Какие метрики или визуализации ты строил в этом проекте с pandas?")
        sent_messages = call_llm.call_args.args[0]
        self.assertEqual(sent_messages[-2], {"role": "assistant", "content": "Был ли у тебя опыт анализа данных?"})
        self.assertIn("pandas для парсинга цен", sent_messages[-1]["content"])

    def test_follow_up_retries_when_model_repeats_question(self):
        prev_q = "Какие проекты на Python ты делал?"
        turns = [InterviewTurn(question=prev_q, answer="Делал REST API на FastAPI с PostgreSQL")]
        with patch(
            "backend.services.interview_agent._call_hades_messages",
            side_effect=[prev_q, "С какими сложностями в работе с PostgreSQL ты столкнулся в этом API?"],
        ) as call_llm:
            reply = follow_up(
                Interview(kind="internship", focus="Бэкенд", history=turns),
                self.request,
                self.account,
                self.db,
            )
        self.assertEqual(call_llm.call_count, 2)
        self.assertFalse(reply["done"])
        self.assertIn("PostgreSQL", reply["question"])

    def test_follow_up_finishes_when_model_says_done_after_two_answers(self):
        turns = [
            InterviewTurn(question="Что уже пробовал в ML?", answer="Обучал трансформеры в PyTorch"),
            InterviewTurn(question="Как обстоят дела с математикой и ЕГЭ?", answer="Профильная математика 92, линейная алгебра хорошо"),
        ]
        with patch("backend.services.interview_agent._call_hades_chat" if False else "backend.services.interview_agent._call_hades_messages", return_value="ГОТОВО"):
            reply = follow_up(
                Interview(kind="university", focus="ML", history=turns),
                self.request,
                self.account,
                self.db,
            )
        self.assertTrue(reply["done"])
        self.assertIsNone(reply["question"])

    def test_follow_up_raises_503_without_canned_templates_when_hades_offline(self):
        with patch("backend.services.interview_agent._call_hades_messages", side_effect=ChatUnavailable("Hades не ответил.")):
            with self.assertRaises(HTTPException) as raised:
                follow_up(Interview(kind="university", focus="SQL"), self.request, self.account, self.db)
        self.assertEqual(raised.exception.status_code, 503)

    def test_results_use_current_profile_and_both_answers(self):
        answers = CompletedInterview(kind="internship", focus="аналитика", detail="SQL", preference="remote")
        records = [{"organization": "Лаборатория", "title": "Стажёр-аналитик"}]
        with patch("backend.api.interview.find_internships", return_value=records) as search:
            result = recommendations(answers, self.request, self.account, self.db)
        search.assert_called_once_with("аналитика", "SQL", "Москва", False, "remote")
        self.assertEqual(result, {"items": records})

    def test_both_kind_returns_universities_and_internships_for_comparison(self):
        answers = CompletedInterview(
            kind="both",
            focus="аналитика",
            detail="SQL и Python",
            university_preference="budget",
            internship_preference="remote",
        )
        unis = [{"organization": "МГУ", "title": "ПМИ"}]
        interns = [{"organization": "Т-Банк", "title": "Т-Старт Аналитика"}]
        with patch("backend.api.interview.find_programs", return_value=unis) as find_u, patch(
            "backend.api.interview.find_internships", return_value=interns,
        ) as find_i:
            result = recommendations(answers, self.request, self.account, self.db)
        find_u.assert_called_once_with("аналитика", "SQL и Python", "Москва", False, "budget")
        find_i.assert_called_once_with("аналитика", "SQL и Python", "Москва", False, "remote")
        self.assertEqual(result["universities"], unis)
        self.assertEqual(result["internships"], interns)

    def test_guest_requires_cookie_for_requested_draft(self):
        answers = CompletedInterview(kind="university", focus="аналитика", detail="SQL", onboarding_id=uuid4())
        with self.assertRaises(HTTPException) as raised:
            recommendations(answers, self.request, None, self.db)
        self.assertEqual(raised.exception.status_code, 410)

    def test_summary_uses_agent_and_flattens_nested_dicts(self):
        req = SummaryRequest(
            kind="university",
            focus="ML",
            detail="LLM и математика",
            strengths=["Математика и логика"],
        )
        nested = '{"strengths_summary": {"Skills": "Отличная база в ML.", "Goals": "Чёткая цель."}, "next_steps": ["1. Выбрать вуз", {"step": "Решить задачи"}]}'
        with patch("backend.services.interview_agent.ask_hades_chat", return_value=nested):
            result = interview_summary(req, self.request, self.account, self.db)
        self.assertEqual(result["strengths_summary"], "Отличная база в ML. Чёткая цель.")
        self.assertEqual(result["next_steps"], ["Выбрать вуз", "Решить задачи"])

    def test_generate_model_routes_populates_comparison_roadmaps(self):
        from backend.schemas.routes import GenerationResult
        from backend.services.interview_agent import generate_model_routes

        llm_json = """
        {
          "recommended": "practice",
          "routes": [
            {
              "id": "admission",
              "title": "Поступление на ПМИ",
              "summary": "Фундаментальная математика и алгоритмы в вузе.",
              "workload": "8 ч/нед.",
              "tradeoff": "Глубокая база, но первый коммерческий опыт позже, чем на стажировке.",
              "steps": [
                {"title": "Подтянуть графы", "description": "Решить 20 задач ЕГЭ на графы и ДП."},
                {"title": "Написать пробник", "description": "Проверить баллы по информатике и математике."},
                {"title": "Сверить проходные", "description": "Сравнить баллы МГУ и СПбГУ."},
                {"title": "Подать документы", "description": "Отправить заявление в приёмную комиссию."}
              ]
            },
            {
              "id": "practice",
              "title": "Стажировка Python Backend",
              "summary": "Быстрый старт в продуктовой разработке через стажёрский отбор.",
              "workload": "6 ч/нед.",
              "tradeoff": "Быстрый практический опыт в команде, но меньше фундаментальной теории.",
              "steps": [
                {"title": "Освоить Git", "description": "Оформить репозиторий FastAPI-проекта с ветками и PR."},
                {"title": "Доработать API", "description": "Добавить тесты и Docker в пет-проект."},
                {"title": "Прорешать алгоритмы", "description": "Подготовиться к контесту Т-Старта."},
                {"title": "Пройти отбор", "description": "Отправить резюме и пройти техническое интервью."}
              ]
            }
          ]
        }
        """
        with patch("backend.services.interview_agent._call_hades_messages", return_value=llm_json):
            routes = generate_model_routes(
                kind="both",
                focus="Python и ML",
                detail="FastAPI, графы",
                strengths=["Программирование"],
                profile={"education": "school_11", "city_name": "Москва"},
                history=[{"question": "Опыт?", "answer": "FastAPI"}],
                base_routes=[{"id": "admission", "format": "Очно", "sources": []}],
                universities=[],
                internships=[],
            )
        self.assertIsNotNone(routes)
        self.assertEqual([r["id"] for r in routes], ["practice", "admission"])
        self.assertEqual(len(routes[0]["steps"]), 4)
        GenerationResult(routes=routes)
