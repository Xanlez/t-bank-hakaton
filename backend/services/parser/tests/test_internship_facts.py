import unittest
from unittest.mock import patch

from requests import Response

from backend.services.internships.facts import DIRECTIONS, extract_facts
from backend.services.parser.recursive_crawler import crawl_recursive, parse_html_node


class InternshipFactsTest(unittest.TestCase):
    def test_extracts_schedule_format_and_track_status(self):
        html = """
            <nav><p>Платим зарплату в рекламном блоке</p></nav>
            <p>Набор открыт</p><h4>Аналитика данных</h4>
            <p>Набор закрыт</p><h4>SOC</h4>
            <div>Можно ли проходить стажировку удалённо?</div>
            <div>Стажировка проходит в гибридном формате.
                <p>Компания компенсирует проезд до офиса.</p>
            </div>
            <div>Сколько длится стажировка?</div>
            <div>От трёх до шести месяцев, от 20 до 40 часов в неделю.</div>
            <p>Зарплата предусмотрена для всех участников.</p>
        """
        _, text, _ = parse_html_node("https://employer.example/internship", html, text_blocks=True)
        facts = extract_facts(text)
        self.assertIn("20 до 40 часов", facts["График и длительность"][0])
        self.assertIn("гибридном формате", facts["Формат и города"][0])
        self.assertNotIn("рекламном блоке", str(facts))
        self.assertEqual(facts[DIRECTIONS], ["Аналитика данных — набор открыт.", "SOC — набор закрыт."])

    def test_extracts_russian_from_utf8_when_http_charset_is_missing(self):
        response = Response()
        response.status_code = 200
        response.headers["Content-Type"] = "text/html"
        response.encoding = "ISO-8859-1"
        response._content = "<p>Минимальный график — 20 часов в неделю.</p>".encode()
        response._content_consumed = True
        with patch("requests.Session.get", return_value=response):
            result = crawl_recursive("https://employer.example/internship", text_blocks=True)
        facts = extract_facts(result["pages"][0]["excerpt"])
        self.assertIn("20 часов", facts["График и длительность"][0])
