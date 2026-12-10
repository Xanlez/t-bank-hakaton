import json
import unittest

from backend.services.internships.facts import DIRECTIONS, extract_facts
from backend.services.internships.vk import vacancy_text


class VkInternshipTest(unittest.TestCase):
    def test_extracts_only_public_fields_of_internships(self):
        page = {
            "vacancies": [
                {"title": "ML-инженер", "internship_type": "internship", "is_opened": True,
                 "format": "hybrid", "employment": "full_time", "business_unit": 1, "skills": [4]},
                {"title": "Другая вакансия", "internship_type": "regular", "is_opened": True},
            ],
            "units": [{"id": 1, "name": "VK Tech"}],
            "skills": {"4": {"name": "PyTorch"}},
        }
        props = {"pageProps": {"page": page, "setCookie": ["не извлекать"]}}
        html = f'<script id="__NEXT_DATA__">{json.dumps({"props": props})}</script>'
        text = vacancy_text("https://internship.vk.company/internship", html)
        self.assertIn("PyTorch", text)
        self.assertIn("гибридный", text)
        self.assertNotIn("Другая вакансия", text)
        self.assertNotIn("не извлекать", text)
        self.assertEqual(extract_facts(text)[DIRECTIONS], ["ML-инженер — набор открыт."])

    def test_extracts_faq_even_when_there_are_no_vacancies(self):
        page = {
            "vacancies": [],
            "faq_items": [
                {"question": "Какие условия стажировки?",
                 "answer": "Стажировка занимает 20 часов в неделю и проходит в гибридном формате."},
                {"question": "Какие этапы отбора?",
                 "answer": "Сначала будет тестовое задание, затем собеседование."},
            ],
        }
        html = f'<script id="__NEXT_DATA__">{json.dumps({"props": {"pageProps": {"page": page}}})}</script>'
        facts = extract_facts(vacancy_text("https://internship.vk.company/internship", html))
        self.assertIn("нет открытых стажировок", facts["Статус набора"][0])
        self.assertIn("20 часов в неделю", facts["График и длительность"][0])
        self.assertIn("собеседование", facts["Отбор и подача заявки"][0])
        self.assertNotIn(DIRECTIONS, facts)
