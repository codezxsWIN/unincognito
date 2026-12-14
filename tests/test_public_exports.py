from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from unincognito.cli import main


class PublicExportTests(unittest.TestCase):
    def test_cli_writes_both_public_files_with_email_redaction(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            graph = root / "output" / "graph.json"
            output = io.StringIO()
            with redirect_stdout(output):
                code = main([
                    "--data", str(root / "db"), "scan", "--email", "subject@example.org",
                    "--context", "Example Adult, Example City", "--adult", "--confirm-consent",
                    "--mode", "offline", "--budget", "1", "--cache", str(root / "receipts"),
                    "--out", str(graph),
                ])
            self.assertEqual(code, 0, output.getvalue())
            result = json.loads(graph.read_text(encoding="utf-8"))
            evidence = json.loads((graph.parent / "email_discovery_evidence.json").read_text())
            identities = json.loads((graph.parent / "discovered_identities.json").read_text())
            self.assertEqual(evidence["evidence"], result["email_discovery_evidence"])
            self.assertEqual(identities["identities"], result["discovered_identities"])
            self.assertEqual(len(evidence["evidence"]), 10)
            self.assertEqual(identities["identities"], [])
            self.assertTrue(all(row.get("confidence", "unknown") == "unknown"
                                for row in evidence["evidence"]))
            self.assertNotIn("subject@example.org", json.dumps([evidence, identities]))
            self.assertEqual(result["state"], "pending")
            self.assertEqual(len(result["graph"]["nodes"]), 1)
