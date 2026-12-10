import unittest

from backend.services.internships.agent import parse_employers


class InternshipEmployerSearchTest(unittest.TestCase):
    def test_extracts_inflected_company_names_and_retains_the_topic(self):
        for question in ("Стажировки Яндекса по аналитике", "Стажировки в Яндексе по аналитике",
                         "Стажировки Young&&Yandex по аналитике"):
            with self.subTest(question=question):
                names, remaining = parse_employers(question)
                self.assertEqual(names, ["yandex"])
                self.assertIn("по аналитике", remaining)
                self.assertNotRegex(remaining, r"Яндекс|Yandex")

    def test_multiple_employers_are_preserved(self):
        names, _ = parse_employers("Стажировка в Яндексе, Т-Старте, ОЗОНе и VK")
        self.assertEqual(names, ["yandex", "t-start", "ozon", "vk"])
