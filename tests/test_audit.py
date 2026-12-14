"""Regressions discovered during the requirements audit, using no private data."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from unincognito.engine import Engine
from unincognito.evaluation import evaluate, metrics
from unincognito.model import Candidate,canonical
from unincognito.platform_registry import platforms
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store

ROOT = Path(__file__).resolve().parents[1]


class HandleProbeAuditTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Store(temporary.name)
        self.store.enroll("chain", "Mira Venkataraman", {"city": "Pune"},
                          ROOT / "fixtures" / "SYNTHETIC-CONSENT.txt", True, "2026-01-01T00:00:00Z", True)
        self.engine = Engine(self.store, "chain", ROOT / "fixtures" / "synthetic", "offline")
        self.node = Candidate("https://github.com/unrelatedhandle", state="ok")
        response = Response(self.node.url, 200, '{"login":"unrelatedhandle"}', {}, "2026-01-01T00:00:00Z", "ok")
        self.engine.nodes[self.node.url] = self.node
        self.engine.pages[self.node.url] = Page(self.node.url, response)

    def test_saturated_search_still_runs_exact_profile_probes(self):
        search_response = Response("https://search.example.org", 200, "busy search", {}, "2026-01-01T00:00:00Z", "ok")
        def absent(url):
            return Page(url, Response(url, 404, "not found", {}, "2026-01-01T00:00:00Z", "absent"))
        with patch.object(self.engine.providers, "async_search", return_value=(search_response, [{}] * 10)), \
             patch.object(self.engine.providers, "async_profile", side_effect=absent) as fetch:
            self.engine.probe_handle(self.node)
        expected={canonical(url) for p in platforms() for url in p.targets(self.node.handle)}-{self.node.url}
        self.assertEqual({call.args[0] for call in fetch.call_args_list},expected)
        self.assertEqual(len(self.engine.nodes), 1)  # Failed probes retain receipts without exhausting graph space.
        attempted=[r for r in self.engine.platform_probes if r.get('source_url')]
        self.assertEqual(len(attempted),len(expected))
        self.assertTrue(all(r['state']=='absent' and r['quote']=='not found' for r in attempted))

    def test_common_handle_observations_are_retained_but_not_expanded(self):
        search_response = Response("https://search.example.org", 200, "some search", {}, "2026-01-01T00:00:00Z", "ok")
        def present(url):
            return Page(url, Response(url, 200, "Public profile", {}, "2026-01-01T00:00:00Z", "ok"))
        with patch.object(self.engine.providers, "async_search", return_value=(search_response, [])), \
             patch.object(self.engine.providers, "async_profile", side_effect=present):
            self.engine.probe_handle(self.node)
        expected={canonical(url) for p in platforms() for url in p.targets(self.node.handle)}-{self.node.url}
        self.assertEqual(len(self.engine.nodes),min(1+len(expected),self.engine.max_nodes))
        self.assertGreater(len(self.engine.platform_probes),45)
        target = self.engine.nodes["https://gitlab.com/unrelatedhandle"]
        with patch.object(self.engine.providers, "async_commits") as commits, patch.object(self.engine, "async_keybase_reverse") as reverse:
            self.engine.expand(target, self.engine.pages[target.url])
        commits.assert_not_called()
        reverse.assert_not_called()
        self.assertTrue(any("fan-out" in note for note in self.engine.notes))


class EvaluationAuditTests(unittest.TestCase):
    def run_record(self, event=None):
        return {"subject_id": "sparse", "subject_name": "Jun Park", "state": "insufficient-evidence",
                "graph": {"nodes": []}, "events": [event] if event else [], "notes": [], "proof_failures": []}

    def truth(self):
        return {"subjects": {"sparse": {"accounts": ["https://gitlab.com/unlinkedj"], "expected_decline": True}}}

    def test_blocked_endpoint_is_not_a_successful_deliberate_decline(self):
        event = {"state": "blocked", "note": "HTTP 403"}
        result = metrics([self.run_record(event)], self.truth())
        self.assertEqual(result["correct_declines"], 0)
        self.assertEqual(result["inconclusive_declines"], 1)

    def test_clean_expected_decline_is_counted(self):
        result = metrics([self.run_record()], self.truth())
        self.assertEqual(result["correct_declines"], 1)
        self.assertEqual(result["inconclusive_declines"], 0)

    def test_corrupt_receipt_is_a_replay_failure(self):
        event = {"state": "unknown", "note": "Corrupt receipt: ValueError"}
        result = metrics([self.run_record(event)], self.truth())
        self.assertEqual(result["cases"][0]["receipt_failures"], 1)

    def test_budget_exhaustion_makes_decline_inconclusive(self):
        run = self.run_record()
        run["notes"] = ["Investigation stopped at wall-clock budget; queued candidates remain visible"]
        result = metrics([run], self.truth())
        self.assertEqual(result["correct_declines"], 0)
        self.assertEqual(result["inconclusive_declines"], 1)

    def test_corrupt_replay_marks_every_affected_ablation_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            truth = self.truth()
            truth["synthetic"] = True
            path = Path(directory) / "truth.json"
            path.write_text(json.dumps(truth))
            cache = Path(directory) / "cache"
            cache.mkdir()
            store = Store(Path(directory) / "db")
            run = self.run_record({"state": "unknown", "note": "Corrupt receipt: ValueError"})
            with patch.object(store, "authorize", return_value={"synthetic": True}), \
                 patch("unincognito.evaluation.Engine") as engine:
                engine.return_value.run.return_value = run
                result = evaluate(store, path, cache, "offline", Path(directory) / "report")
            self.assertTrue(all(not m["replay_complete"] for m in result["metrics"].values()))

    def test_mixed_synthetic_and_volunteer_cohort_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            truth = {"synthetic": False, "subjects": {"one": {"accounts": []}, "two": {"accounts": []}}}
            path = Path(directory) / "truth.json"
            path.write_text(json.dumps(truth))
            store = Store(Path(directory) / "db")
            with patch.object(store, "authorize", side_effect=lambda s, mode: {"synthetic": s == "one"}), \
                 patch("unincognito.evaluation.Engine") as engine:
                with self.assertRaises(ValueError):
                    evaluate(store, path, Path(directory) / "cache", "offline", Path(directory) / "report")
                engine.assert_not_called()


if __name__ == "__main__":
    unittest.main()
