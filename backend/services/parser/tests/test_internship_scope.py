import unittest
from unittest.mock import patch

from requests import Response

from backend.services.internships.crawl import allowed_url
from backend.services.parser.recursive_crawler import crawl_recursive


class InternshipScopeTest(unittest.TestCase):
    def test_external_redirect_is_never_requested(self):
        root = "https://education.tbank.ru/start"
        response = Response()
        response.status_code = 302
        response._content = b""
        response._content_consumed = True
        response.headers["Location"] = "https://another.example/start"
        with patch("requests.Session.get", return_value=response) as get:
            result = crawl_recursive(root, url_allowed=lambda url: allowed_url(url, root), ca_bundle="tstart-root.pem")

        get.assert_called_once_with(root, timeout=25, allow_redirects=False, verify="tstart-root.pem")
        self.assertEqual(result["pages"][0]["status"], "error")
        self.assertIn("outside crawl scope", result["pages"][0]["error"])

    def test_scope_keeps_tracks_and_excludes_other_sections(self):
        root = "https://yandex.ru/yaintern/internship"
        self.assertTrue(allowed_url("https://yandex.ru/yaintern/backend", root))
        self.assertFalse(allowed_url("https://yandex.ru/yaintern/%2e%2e/jobs/", root))
        self.assertFalse(allowed_url("https://yandex.ru.example/yaintern/backend", root))
