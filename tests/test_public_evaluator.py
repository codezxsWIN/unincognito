import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from unincognito.evaluation import evaluate, metrics
from unincognito.model import now
from unincognito.store import Store


class PublicEvaluatorTests(unittest.TestCase):
    def test_typed_metadata_nodes_are_excluded_from_profile_metrics(self):
        run = dict(subject_id="s", subject_name="Example Adult", public_web_mode=True,
                   state="partial", events=[], graph=dict(nodes=[
                       dict(url="subject:s", kind="name_seed", provided_seed=True),
                       dict(url="handle:abc", kind="handle_lead"),
                       dict(url="https://haveibeenpwned.com/PwnedWebsites#Example", kind="breach_record"),
                       dict(url="https://github.com/seed", kind="public_profile", provided_seed=True),
                       dict(url="https://github.com/discovered", kind="public_profile",
                            tier="lead", state="fetched", namesake_status="confirmed_by_context"),
                   ], edges=[]))
        truth = {"subjects": {"s": {"accounts": [
            "https://github.com/seed", "https://github.com/discovered"]}}}
        result = metrics([run], truth)
        self.assertEqual(result["candidate_precision"], 1)
        self.assertEqual(result["candidate_recall"], 1)
        self.assertEqual(result["candidate_total"], 1)
        self.assertEqual(result["high_total"], 0)
        self.assertIsNone(result["high_precision"])

    def test_synthetic_offline_evaluation_keeps_frozen_corpus_unchanged(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = Store(root / "db")
            store.enroll_digest("s", "Synthetic Adult", {"seed_email": "subject@example.org"},
                                "a" * 64, "synthetic-test", True, now(), synthetic=True)
            truth = root / "truth.json"
            truth.write_text(json.dumps({"synthetic": True, "subjects": {"s": {"accounts": []}}}))
            cache = root / "receipts"
            cache.mkdir()
            result = evaluate(store, truth, cache, "offline", root / "out")
            self.assertTrue(result["synthetic"])
            self.assertEqual(result["cohort_size"], 1)
            self.assertEqual(len(result["metrics"]), 7)
            self.assertTrue((root / "out" / "evaluation.json").exists())
            self.assertTrue((root / "out" / "receipt-snapshot.zip").exists())
            self.assertEqual(result["metrics"]["full"]["candidate_total"], 0)
            self.assertFalse(result["metrics"]["full"]["replay_complete"])
