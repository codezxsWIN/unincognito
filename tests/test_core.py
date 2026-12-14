from __future__ import annotations
from copy import deepcopy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError

from unincognito.engine import Engine
from unincognito.evaluation import metrics, non_obvious, evaluate
from unincognito.model import Candidate, Evidence, canonical, score, digest, MECHANISMS
from unincognito.net import Response, Transport, check_public, state_for, search_url
from unincognito.proofs import verify_binding
from unincognito.providers import Providers, ProfileHTML, groq_results
from unincognito.store import Store

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("synthetic", ROOT / "scripts" / "build_synthetic.py")
synthetic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(synthetic)


class ScoringTests(unittest.TestCase):
    def evidence(self, mechanism="context", source="https://one.example.org", hard=False, parent="subject:test", body="a", hop=1):
        return Evidence(parent, "https://github.com/candidate", mechanism, source, "quoted evidence", digest(body.encode()), hop, hard=hard)

    def candidate(self, *evidence):
        return Candidate("https://github.com/candidate", state="ok", evidence=list(evidence))

    def test_soft_only_never_high(self):
        c = self.candidate(*(self.evidence(source=f"https://source{i}.example.org", body=str(i)) for i in range(20)))
        score(c, {"subject:test": 1})
        self.assertLess(c.score, .85)
        self.assertNotEqual(c.tier, "high")

    def test_one_hard_source_cannot_be_high(self):
        c = self.candidate(self.evidence("proof", hard=True))
        score(c, {"subject:test": 1})
        self.assertEqual(c.tier, "probable")
        self.assertEqual(c.score, .84)

    def test_independent_hard_sources_can_be_high(self):
        c = self.candidate(self.evidence("proof", hard=True), self.evidence("crosslink", "https://two.example.net", True, body="b"))
        score(c, {"subject:test": 1})
        self.assertEqual(c.tier, "high")

    def test_duplicate_page_does_not_inflate(self):
        a = self.evidence("proof", hard=True)
        c = self.candidate(a, deepcopy(a), self.evidence("crosslink", hard=True))
        score(c, {"subject:test": 1})
        self.assertEqual(c.score, .84)

    def test_copied_content_is_one_source(self):
        c = self.candidate(self.evidence("proof", hard=True), self.evidence("proof", "https://two.example.net", True))
        score(c, {"subject:test": 1})
        self.assertEqual(c.score, .84)

    def test_hop_decay(self):
        near = self.candidate(self.evidence("crosslink", hard=True, hop=1))
        far = self.candidate(self.evidence("crosslink", hard=True, hop=4))
        for c in (near, far):
            score(c, {"subject:test": 1})
        self.assertGreater(near.score, far.score)

    def test_unknown_cannot_be_high(self):
        c = self.candidate(self.evidence("proof", hard=True), self.evidence("proof", "https://two.example.net", True, body="b"))
        c.state = "unknown"
        score(c, {"subject:test": 1})
        self.assertLessEqual(c.score, .64)

    def test_self_link_and_unsupported_parent_cannot_bootstrap(self):
        c = self.candidate(self.evidence("proof", hard=True, parent="https://github.com/candidate"))
        score(c, {c.url: 1})
        self.assertEqual(c.score, 0)
        c.evidence = [self.evidence("proof", hard=True)]
        score(c, {"subject:test": 0})
        self.assertEqual(c.score, 0)

    def test_absence_rejects_without_discarding_evidence(self):
        c = self.candidate(self.evidence("proof", hard=True))
        c.state = "absent"
        score(c, {"subject:test": 1})
        self.assertEqual((c.tier, c.score, len(c.evidence)), ("rejected", 0, 1))


class ConsentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        self.note = Path(self.temp.name) / "signed.txt"
        self.note.write_text("Local operator attests this document was signed by an adult volunteer")

    def enroll(self, synthetic=False):
        return self.store.enroll("test", "Test Adult", {"city": "Pune"}, self.note, True, "2026-01-01T00:00:00Z", synthetic)

    def test_missing_consent_refuses_before_http(self):
        with patch("httpx.AsyncClient.send") as request:
            with self.assertRaises(PermissionError):
                Engine(self.store, "absent", Path(self.temp.name) / "cache")
            request.assert_not_called()

    def test_minor_refused(self):
        with self.assertRaises(ValueError):
            self.store.enroll("test", "Test", {"city": "Pune"}, self.note, False, "2026-01-01T00:00:00Z")

    def test_revocation_is_checked_for_each_request(self):
        self.enroll()
        engine = Engine(self.store, "test", Path(self.temp.name) / "cache", "offline")
        self.store.revoke("test")
        with self.assertRaises(PermissionError):
            engine.net.get("https://github.com/test")

    def test_synthetic_cannot_authorize_live(self):
        self.enroll(True)
        with self.assertRaises(PermissionError):
            self.store.authorize("test", "live")

    def test_hash_only_document_storage(self):
        record = self.enroll()
        self.assertEqual(record["consent_sha256"], digest(self.note.read_bytes()))
        self.assertNotIn(self.note.read_text(), json.dumps(record))

    def test_future_and_missing_timezone_consent_refused(self):
        for timestamp in ("2999-01-01T00:00:00Z", "2026-01-01"):
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                self.store.enroll("test", "Test", {"city": "Pune"}, self.note, True, timestamp)


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_missing_offline_receipt_is_unknown_without_network(self):
        net = Transport(self.temp.name, "offline")
        with patch.object(net, "_request") as request:
            r = net.get("https://public.example.org/profile")
            self.assertEqual(r.state, "unknown")
            self.assertEqual(net.used, 0)
            request.assert_not_called()

    def test_corrupt_receipt_is_not_silently_trusted(self):
        net = Transport(self.temp.name, "offline")
        r = Response("https://public.example.org", 200, "Original content", {}, "2026-01-01T00:00:00+00:00", "ok")
        net.put(r)
        (Path(self.temp.name) / "bodies" / r.body_hash).write_text("tampered")
        self.assertEqual(net.get(r.url).state, "unknown")

    def test_403_429_empty_404_have_distinct_meanings(self):
        self.assertEqual(state_for(403, "Forbidden", {}), "blocked")
        self.assertEqual(state_for(429, "slow down", {}), "rate_limited")
        self.assertEqual(state_for(200, "", {}), "unknown")
        self.assertEqual(state_for(404, "Not found", {}), "absent")

    def test_private_and_metadata_destinations_refused(self):
        for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1"):
            with self.subTest(address=address), patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", (address, 443))]):
                with self.assertRaises(ValueError):
                    check_public("https://example.org")

    def test_redirect_is_revalidated_before_connection(self):
        net = Transport(self.temp.name)
        headers = {"Location": "http://127.0.0.1/latest/meta-data"}
        def public(url):
            if "127.0.0.1" in url:
                raise ValueError("private address")
        with patch("unincognito.net.check_public", side_effect=public), patch.object(net, "_request", return_value=(302, headers, b"")) as request:
            r = net.get("https://public.example.org", api=True)
            self.assertEqual(r.state, "blocked")
            self.assertEqual(request.call_count, 1)

    def test_retry_after_is_respected_without_waiting_past_budget(self):
        net = Transport(self.temp.name)
        with patch("unincognito.net.check_public"), patch.object(net, "_request", return_value=(429, {"Retry-After": "120"}, b"limited")) as request, patch("asyncio.sleep") as sleep:
            r = net.get("https://public.example.org", api=True)
            self.assertEqual(r.state, "rate_limited")
            self.assertEqual(request.call_count, 1)
            sleep.assert_not_called()

    def test_transient_error_retries_then_succeeds(self):
        net = Transport(self.temp.name)
        with patch("unincognito.net.check_public"), patch.object(net, "_request", side_effect=[(503, {}, b"down"), (200, {"Content-Type": "application/json"}, b'{"ok":true}')]) as request, patch("asyncio.sleep"):
            self.assertEqual(net.get("https://public.example.org", api=True).state, "ok")
            self.assertEqual(request.call_count, 2)

    def test_budget_includes_actual_requests(self):
        net = Transport(self.temp.name, budget=0)
        with patch.object(net, "_request") as request:
            self.assertEqual(net.get("https://public.example.org").state, "unknown")
            request.assert_not_called()


class ProofTests(unittest.TestCase):
    def test_real_ed25519_v1_and_v2_signatures(self):
        for version in (1, 2):
            entry, kid = synthetic.binding("nimbuskey", "silversignal", version)
            self.assertEqual(verify_binding(entry, "nimbuskey", "github", "silversignal", {kid}), entry["payload_json"])

    def test_tampered_inner_payload_is_rejected(self):
        entry, kid = synthetic.binding("nimbuskey", "silversignal")
        entry["payload_json"] = entry["payload_json"].replace("silversignal", "wrongperson")
        with self.assertRaises(ValueError):
            verify_binding(entry, "nimbuskey", "github", "wrongperson", {kid})

    def test_wrong_owner_key_expiry_or_revocation_rejected(self):
        entry, kid = synthetic.binding("nimbuskey", "silversignal")
        for kwargs in ({"handle": "wrong"}, {"trusted_kids": set()}, {"username": "wrong"}, {"current_time": 9999999999}):
            args = dict(entry=entry, username="nimbuskey", service="github", handle="silversignal", trusted_kids={kid})
            args.update(kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                verify_binding(**args)
        entry["rtime"] = 1
        with self.assertRaises(ValueError):
            verify_binding(entry, "nimbuskey", "github", "silversignal", {kid})


class SearchProviderTests(unittest.TestCase):
    def response(self, message):
        return Response("https://api.groq.com/openai/v1/chat/completions", 200,
                        json.dumps({"choices": [{"message": message}]}), {}, "2026-01-01T00:00:00Z", "ok")

    def test_generated_links_never_become_candidates(self):
        response = self.response({"content": "Found https://github.com/invented", "executed_tools": []})
        self.assertEqual(groq_results(response), [])
        self.assertEqual(response.state, "unknown")

    def test_only_structured_search_tool_records_are_used(self):
        tool = {"type": "browser_search", "name": "browser.search", "arguments": '{"query":"test"}',
                "search_results": {"results": [{"url": "https://github.com/real", "title": "Search result", "content": "snippet"}]}}
        response = self.response({"content": "https://github.com/invented", "executed_tools": [tool]})
        self.assertEqual([r["url"] for r in groq_results(response)], ["https://github.com/real"])

    def test_rewritten_search_query_is_disclosed(self):
        response = self.response({"executed_tools": [{"type": "browser_search", "name": "browser.search", "arguments": '{"query":"changed"}', "search_results": {"results": []}}]})
        response.request_body = json.dumps({"messages": [{"role": "user", "content": '"exact"'}]})
        groq_results(response)
        self.assertIn("rewritten", response.note)

    def test_live_recorded_search_replays_without_key(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict("os.environ", {}, clear=True):
            net = Transport(ROOT / "fixtures" / "contracts-groq", "offline")
            provider = Providers(net, "groq")
            # Replay the exact historical request, not a changed prompt under its cache key.
            metadata = next(json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "fixtures" / "contracts-groq").glob("*.json")
                            if "request_body" in json.loads(p.read_text(encoding="utf-8")))
            with patch.object(net, "_request") as network, patch("unincognito.providers.groq_search_payload", return_value=json.loads(metadata["request_body"])):
                response, results = provider.search("Keybase Ed25519 signature packet documentation")
                network.assert_not_called()
            self.assertEqual(response.state, "unknown")
            self.assertIn("incomplete search scope", response.note)
            self.assertTrue(any("keybase.io" in result["url"] for result in results))

    def test_malformed_json_updates_visible_network_event(self):
        with tempfile.TemporaryDirectory() as temp:
            net = Transport(temp, "offline")
            response = net.log(Response("https://example.org", 200, "not json", {}, "2026-01-01T00:00:00Z", "ok"))
            self.assertIsNone(response.json())
            self.assertEqual(net.events[0]["state"], "malformed")


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        for s in json.loads((ROOT / "fixtures" / "roster.json").read_text()):
            self.store.enroll(s["id"], s["name"], s["context"], ROOT / "fixtures" / "SYNTHETIC-CONSENT.txt", True, "2026-01-01T00:00:00Z", True)

    def run_case(self, subject, disabled=()):
        with patch("httpx.AsyncClient.send", side_effect=AssertionError("offline attempted network")):
            return Engine(self.store, subject, ROOT / "fixtures" / "synthetic", "offline", disabled).run()

    def test_nonlexical_chain_uses_all_five_mechanisms(self):
        result = self.run_case("chain")
        accounts = {n["url"] for n in result["graph"]["nodes"] if n["tier"] in ("probable", "high")}
        self.assertIn("https://github.com/silversignal", accounts)
        self.assertIn("https://github.com/quietfern", accounts)
        gitlab=next(n for n in result['graph']['nodes'] if n['url']=='https://gitlab.com/obsidiankite')
        self.assertEqual(gitlab['state'],'ok')
        # An unresolved Bluesky alternative prevents a scarcity claim. Retain
        # the actual GitLab account without promoting handle reuse to hard proof.
        self.assertEqual(gitlab['tier'],'possible')
        self.assertFalse(any(e['hard'] for e in gitlab['evidence'] if e['mechanism']=='handle'))
        mechanisms = {e["mechanism"] for e in result["graph"]["edges"]}
        self.assertTrue(set(MECHANISMS) <= mechanisms)
        self.assertEqual(result["requests"], 0)
        self.assertFalse(result["proof_failures"])

    def test_proof_removal_changes_discovery(self):
        result = self.run_case("chain", ("proof",))
        self.assertNotIn("https://github.com/silversignal", {n["url"] for n in result["graph"]["nodes"]})

    def test_correct_decline_and_wrong_candidate_are_visible(self):
        sparse = self.run_case("sparse")
        self.assertEqual(sparse["state"], "insufficient-evidence")
        collision = self.run_case("collision")
        wrong = next(n for n in collision["graph"]["nodes"] if n["url"].endswith("devshah-other"))
        self.assertNotEqual(wrong["tier"], "high")
        self.assertTrue(wrong["evidence"])

    def test_evidence_hashes_resolve_and_blind_inputs_exclude_truth(self):
        engine = Engine(self.store, "chain", ROOT / "fixtures" / "synthetic", "offline")
        self.assertNotIn("accounts", engine.subject)
        run = engine.run()
        for e in run["graph"]["edges"]:
            body = ROOT / "fixtures" / "synthetic" / "bodies" / e["source_hash"]
            self.assertEqual(digest(body.read_bytes()), e["source_hash"])

    def test_all_ablations_have_complete_receipt_replay(self):
        result = evaluate(self.store, ROOT / "fixtures" / "ground-truth.synthetic.json", ROOT / "fixtures" / "synthetic", "offline", Path(self.temp.name) / "report")
        self.assertTrue(result["synthetic"])
        self.assertEqual(len(result["metrics"]), 7)
        self.assertTrue(all(m["replay_complete"] for m in result["metrics"].values()))
        self.assertIsNone(result["metrics"]["full"]["high_precision"])

    def test_name_only_baseline_does_not_chain(self):
        result = self.run_case("chain", MECHANISMS)
        self.assertEqual(len(result["graph"]["nodes"]), 1)

    def test_context_matching_does_not_reset_structural_hops(self):
        result = self.run_case("chain")
        handle = next(n for n in result["graph"]["nodes"] if n["url"] == "https://gitlab.com/obsidiankite")
        self.assertEqual(handle["hop"], 3)
        self.assertTrue(all(n["hop"] <= 4 for n in result["graph"]["nodes"]))
        self.assertLessEqual(len(result["queries"]), result["limits"]["searches"])

    def test_no_accounts_and_missing_receipts_have_real_states(self):
        empty_cache = Path(self.temp.name) / "empty"
        run = Engine(self.store, "sparse", empty_cache, "offline").run()
        self.assertEqual(run["state"], "error")

    def test_structured_sameas_and_relme_parser(self):
        p = ProfileHTML("https://person.example.org")
        p.feed('<title>Person</title><script type="application/ld+json">{"@type":"Person","sameAs":["https://github.com/one"]}</script><a rel="me" href="https://gitlab.com/two">Code</a>')
        self.assertEqual(len(p.links), 2)
        self.assertTrue(all(link[2] for link in p.links))

    def test_api_projection_canonicalization(self):
        self.assertEqual(canonical("http://www.twitter.com/SomeHandle/?tracking=1"), "https://x.com/somehandle")
        self.assertTrue(non_obvious("https://github.com/zypnix", "Akshay Kumar"))
        self.assertFalse(non_obvious("https://github.com/akshaydev", "Akshay Kumar"))


if __name__ == "__main__":
    unittest.main()
