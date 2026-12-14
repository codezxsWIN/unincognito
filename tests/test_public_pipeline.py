import json
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

from unincognito.coverage import OUTCOMES, coverage_matrix, coverage_summary
from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.store import Store


STAMP = "2026-12-09T09:00:00+00:00"


class CoverageTests(unittest.TestCase):
    def test_every_category_is_counted_with_explicit_denominator(self):
        rows = [
            dict(type="public_page", http_status=200, state="ok"),
            dict(type="email_search_no_results", http_status=200, state="no_results"),
            dict(type="public_page_fetch_result", http_status=404, state="absent"),
            dict(type="public_page_fetch_result", http_status=0, state="blocked",
                 reason="robots.txt disallows this URL"),
            dict(type="hibp_key_missing", state="unknown"),
            dict(type="email_search_rate_limited", http_status=429, state="rate_limited"),
            dict(type="public_page_fetch_result", http_status=200, state="empty_response"),
            dict(type="gravatar_parse_failure", http_status=200, state="malformed"),
            dict(type="email_search_budget_exhausted", state="budget_exhausted"),
            dict(type="public_page_fetch_result", state="skipped_with_reason"),
        ]
        cells = coverage_matrix(rows, [])
        summary = coverage_summary(cells, 8)
        self.assertEqual({cell["result"] for cell in cells}, set(OUTCOMES))
        self.assertEqual(summary["denominator"], 10)
        self.assertEqual(summary["wire_requests"], 8)
        self.assertEqual(sum(summary["counts"].values()), 10)
        self.assertEqual(sum(summary["percentages"].values()), 100)


class PublicPipelineTests(unittest.TestCase):
    def test_deadline_preserves_expansion_evidence_queues_and_coverage_in_final_json(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            seed = 'https://github.com/seed_alias'
            page = 'https://published.example/contact'
            engine = self.engine(root, {}, [seed])
            engine.time_limit = engine.net.time_limit = 0.3
            engine.net.put(Response(seed, 200, '<p>@first_alias</p>', {'content-type': 'text/html'}, STAMP, 'ok'))
            engine.net.put(Response(page, 200, '<p>first_alias @second_alias</p>', {'content-type': 'text/html'}, STAMP, 'ok'))
            calls = 0

            async def search(query):
                nonlocal calls
                calls += 1
                if calls > 1:
                    await asyncio.sleep(10)
                return Response('https://search.example', 200, '{}', {}, STAMP, 'ok'), [{'url': page}]

            with patch.object(engine.providers, 'async_search', side_effect=search):
                result = engine.run()
            self.assertEqual(result['state'], 'partial')
            self.assertTrue(result['email_wave2_queue'])
            self.assertEqual([item['handle'] for item in result['email_wave3_queue']], ['second_alias'])
            self.assertTrue(any(row.get('source_url') == page and row.get('quote') == 'first_alias @second_alias'
                                for row in result['email_discovery_evidence']))
            self.assertTrue(any(edge['source_url'] == page for edge in result['graph']['edges']))
            self.assertGreater(result['coverage_summary']['counts']['budget_exhausted'], 0)
            self.assertTrue(all(entry['status'] != 'queued' for wave in (2, 3)
                                for entry in result[f'email_wave{wave}_queue']))

    def engine(self, root, context, profiles=(), budget=20):
        store = Store(root / "db")
        store.confirm("subject", "Example Adult", context, True, True, seed_profiles=profiles)
        return Engine(store, "subject", root / "cache", "offline", budget=budget,
                      use_prior_hints=False)

    def test_email_normal_entry_counts_wire_requests_and_never_calls_profile_adapters(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            address = "Subject@Example.org"
            engine = self.engine(root, {"seed_email": address, "city": "Thane"})
            engine.net.mode = "live"
            engine._email_hibp_key = "a" * 32
            fetched = []

            async def request(method, url, headers, body, timeout):
                fetched.append(url)
                parsed = urlsplit(url)
                if parsed.hostname == "haveibeenpwned.com":
                    result = [{"Name": "Example", "Title": "Example", "Domain": "example.net",
                               "BreachDate": "2020-01-01", "DataClasses": ["Email addresses"]}]
                    return 200, {"content-type": "application/json"}, json.dumps(result).encode()
                if parsed.hostname == "en.gravatar.com":
                    return 404, {}, b""
                if parsed.hostname == "api.search.brave.com":
                    query = parse_qs(parsed.query)["q"][0]
                    hits = [{"url": "https://published.example/contact"}] if query == f'"{address}"' else []
                    return 200, {"content-type": "application/json"}, json.dumps({"web": {"results": hits}}).encode()
                if parsed.path == "/robots.txt":
                    return 200, {"content-type": "text/plain"}, b"User-agent: *\nAllow: /\n"
                self.assertEqual(url, "https://published.example/contact")
                return 200, {"content-type": "text/html"}, f"<p>Thane {address} @sample_handle</p>".encode()

            with patch.dict("os.environ", {"BRAVE_SEARCH_API_KEY": "fixture-key"}), \
                 patch("unincognito.net.check_public"), \
                 patch("unincognito.net.asyncio.sleep", new_callable=AsyncMock), \
                 patch.object(engine.net, "_request", side_effect=request), \
                 patch.object(engine.providers, "async_profile", side_effect=AssertionError("constructed adapter")), \
                 patch.object(engine, "async_probe_handle", side_effect=AssertionError("handle probe")):
                result = engine.run()
            self.assertTrue(result["public_web_mode"])
            self.assertEqual(engine.net.minimum_intervals["*"], 3)
            self.assertEqual(result["requests"], len(fetched))
            self.assertEqual(result["requests"], len(result["http_attempts"]))
            self.assertLessEqual(result["requests"], engine.request_limit)
            self.assertTrue(result["email_wave2_queue"])
            self.assertEqual(result["email_wave2_queue"][0]["handle"], "sample_handle")
            self.assertEqual(sum(result["coverage_summary"]["counts"].values()),
                             result["coverage_summary"]["denominator"])
            evidence_ids = {row["id"] for row in result["graph"]["evidence"]}
            self.assertTrue(all(edge["evidence_id"] in evidence_ids for edge in result["graph"]["edges"]))
            seed = next(node for node in result["graph"]["nodes"] if node["kind"] == "email_seed")
            self.assertEqual(seed["identifier"], address)
            seed.pop("identifier")
            self.assertNotIn(address, json.dumps(result))
            self.assertTrue(any(row["type"] == "hibp_breach" for row in result["email_discovery_evidence"]))
            checkpoints = list((root / "public-runs").rglob("wave-queues.json"))
            self.assertEqual(len(checkpoints), 1)
            for path in checkpoints:
                self.assertNotIn(address, path.read_text(encoding="utf-8"))

    def test_pacing_waits_three_seconds_between_same_domain_requests(self):
        import asyncio
        with TemporaryDirectory() as directory:
            engine = self.engine(Path(directory), {"seed_email": "subject@example.org"})
            engine.net.mode = "live"
            engine.net.minimum_intervals["*"] = 3

            async def requests():
                await engine.net.async_get("https://published.example/one", api=True)
                await engine.net.async_get("https://published.example/two", api=True)

            with patch("unincognito.net.check_public"), \
                 patch("unincognito.net.asyncio.sleep", new_callable=AsyncMock) as sleep, \
                 patch.object(engine.net, "_request", AsyncMock(return_value=(200, {}, b"content"))):
                asyncio.run(requests())
            self.assertEqual(engine.net.used, 2)
            self.assertEqual(sleep.await_count, 1)
            self.assertGreater(sleep.await_args.args[0], 2.5)

    def test_profile_and_name_inputs_use_public_fetch_or_search(self):
        for profiles in (["https://github.com/sample"], []):
            with self.subTest(profiles=profiles), TemporaryDirectory() as directory:
                engine = self.engine(Path(directory), {"city": "Thane"}, profiles, budget=2)
                url = "https://github.com/sample"
                engine.net.put(Response(url, 200, "<p>Public profile</p>",
                                        {"content-type": "text/html"}, STAMP, "ok"))
                search = Response("https://search.example", 200, "{}", {}, STAMP, "ok")
                with patch.object(engine.providers, "async_search", AsyncMock(return_value=(search, []))), \
                     patch.object(engine.providers, "async_profile", side_effect=AssertionError("adapter")):
                    result = engine.run()
                self.assertTrue(result["public_web_mode"])
                self.assertEqual(result["graph"]["nodes"][0]["kind"],
                                 "public_profile" if profiles else "name_seed")
