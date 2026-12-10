import json
import unittest
from pathlib import Path
from unittest.mock import patch

from requests import Response

from backend.services.parser.recursive_crawler import crawl_recursive


class SyntheticUniversityTest(unittest.TestCase):
    def test_gozyava_admission_data_matches_reference(self):
        fixture = Path(__file__).parent / "fixtures" / "gozyava"
        start_url = "https://gozyava.test/"
        pages = {
            start_url: "index.html",
            f"{start_url}programs": "programs.html",
        }

        def serve_fixture(url, **kwargs):
            response = Response()
            response.url = url
            response.status_code = 200
            response.encoding = "utf-8"
            response.headers["Content-Type"] = "text/html; charset=utf-8"
            response._content = (fixture / pages[url]).read_bytes()
            return response

        with patch("requests.Session.get", side_effect=serve_fixture):
            result = crawl_recursive(start_url)

        self.assertEqual(
            [(page["url"], page["depth"], page["status"]) for page in result["pages"]],
            [(start_url, 0, "ok"), (f"{start_url}programs", 1, "ok")],
        )
        expected = json.loads((fixture / "expected.json").read_text(encoding="utf-8"))
        self.assertEqual(result["entities"], expected)
