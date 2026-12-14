import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from unincognito.configuration import load_local_env
from unincognito.net import Transport
from unincognito.providers import Providers
from unincognito.server import provider_readiness


class TavilyTests(unittest.TestCase):
    def search_response(self, directory, payload, status=200):
        net = Transport(directory, "live", max_attempts=1)
        request = AsyncMock(return_value=(status, {"content-type": "application/json"},
                                         json.dumps(payload).encode()))
        with patch("unincognito.net.check_public"), patch.object(net, "_request", request):
            response, results = Providers(net, "tavily").search('"examplealias"')
        return net, request, response, results

    def test_search_uses_header_auth_and_preserves_receipts_for_offline_replay(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test-secret"}, clear=True):
            net, request, response, results = self.search_response(directory, {
                "answer": "An unverified generated answer", "results": [
                    {"url": "https://github.com/examplealias", "title": "Example alias", "content": "Published snippet", "score": 0.8},
                    {"url": "javascript:alert(1)", "title": "Invalid URL"},
                ]})
            self.assertEqual(response.state, "ok")
            self.assertEqual(results, [{"url": "https://github.com/examplealias", "title": "Example alias", "description": "Published snippet", "score": 0.8, "relevance_state": "candidate"}])
            args = request.call_args.args
            self.assertEqual(args[0:2], ("POST", "https://api.tavily.com/search"))
            self.assertEqual(args[2]["Authorization"], "Bearer tvly-test-secret")
            payload = json.loads(args[3])
            self.assertEqual(payload["query"], '"examplealias"')
            self.assertEqual(payload["search_depth"], "basic")
            self.assertIs(payload["auto_parameters"], False)
            self.assertIs(payload["include_answer"], False)
            self.assertIs(payload["include_raw_content"], False)
            self.assertNotIn("api_key", payload)
            self.assertEqual(net.used, 1)
            self.assertNotIn("tvly-test-secret", json.dumps(net.events + net.http_attempts))
            for path in Path(directory).rglob("*"):
                if path.is_file():
                    self.assertNotIn(b"tvly-test-secret", path.read_bytes())
            with patch.dict(os.environ, {}, clear=True):
                replay = Transport(directory, "offline")
                provider = Providers(replay)
                self.assertEqual(provider.search_provider, "tavily")
                with patch.object(replay, "_request") as wire:
                    saved, saved_results = provider.search('"examplealias"')
                wire.assert_not_called()
                self.assertEqual(saved.body_hash, response.body_hash)
                self.assertEqual(saved_results, results)

    def test_missing_key_is_explicit_and_sends_no_request(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            net, request, response, results = self.search_response(directory, {"results": []})
            request.assert_not_called()
            self.assertEqual(net.used, 0)
            self.assertEqual(response.status, 0)
            self.assertEqual(response.note, "TAVILY_API_KEY is not set")
            self.assertEqual(results, [])

    def test_error_responses_are_not_treated_as_empty_success(self):
        for status, state in ((401, "blocked"), (403, "blocked"), (429, "rate_limited"),
                              (432, "rate_limited"), (433, "rate_limited")):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=True):
                _, request, response, results = self.search_response(directory, {"detail": {"error": "API error"}}, status)
                self.assertEqual(request.await_count, 1)
                self.assertEqual(response.status, status)
                self.assertEqual(response.state, state)
                self.assertEqual(results, [])

    def test_empty_results_and_malformed_result_lists_are_distinguished(self):
        for payload, state in (({"results": []}, "ok"), ({"results": {}}, "malformed"), ({"answer": "No results"}, "malformed")):
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"}, clear=True):
                _, _, response, results = self.search_response(directory, payload)
                self.assertEqual(response.state, state)
                self.assertEqual(results, [])

    def test_readiness_and_provider_select_tavily_without_exposing_the_key(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test-secret"}, clear=True):
            self.assertEqual(Providers(Transport(directory)).search_provider, "tavily")
            ready = provider_readiness(directory)
            self.assertEqual(ready["provider"], "tavily")
            self.assertTrue(ready["configured"])
            self.assertEqual(ready["state"], "configured_not_validated")
            self.assertNotIn("tvly-test-secret", json.dumps(ready))
            Transport(directory).remember_cooldown("api.tavily.com", 60)
            self.assertEqual(provider_readiness(directory)["state"], "cooldown")

    def test_local_env_loads_literal_values_and_preserves_process_overrides(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / ".env"
            path.write_text('# Local search settings\nUNINCOGNITO_SEARCH_PROVIDER=tavily\nTAVILY_API_KEY="tvly-local"\nUNRELATED_SETTING=ignored\n', encoding="utf-8-sig")
            load_local_env(path)
            self.assertEqual(os.environ["UNINCOGNITO_SEARCH_PROVIDER"], "tavily")
            self.assertEqual(os.environ["TAVILY_API_KEY"], "tvly-local")
            self.assertNotIn("UNRELATED_SETTING", os.environ)
            os.environ["TAVILY_API_KEY"] = "tvly-process"
            load_local_env(path)
            self.assertEqual(os.environ["TAVILY_API_KEY"], "tvly-process")

    def test_invalid_local_env_reports_line_number_without_secret(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / ".env"
            path.write_text('TAVILY_API_KEY="tvly-secret', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"^Unclosed .env value on line 1$"):
                load_local_env(path)
            self.assertNotIn("TAVILY_API_KEY", os.environ)

    def test_local_env_missing_file_and_blank_key_are_safe(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / ".env"
            load_local_env(path)
            path.write_text("TAVILY_API_KEY=\n", encoding="utf-8")
            load_local_env(path)
            self.assertNotIn("TAVILY_API_KEY", os.environ)
