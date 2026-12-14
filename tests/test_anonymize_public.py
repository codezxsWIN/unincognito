from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import quote

from unincognito.anonymize import Anonymizer
from unincognito.cli import main
from unincognito.net import Response
from unincognito.providers import Providers


STAMP = "2026-12-09T09:00:00+00:00"


class PublicAnonymizationTests(unittest.TestCase):
    def test_cli_pipeline_masks_every_export_and_logged_handle_consistently(self):
        address, handle = "subject@example.org", "private.alias-23"
        url = "https://github.com/" + handle
        search_body = {"web": {"results": [{"url": url}]}}
        search = Response("https://search.example/?q=" + quote(address, safe=""),
                          200, json.dumps(search_body), {}, STAMP, "ok")
        html = f'<meta name="description" content="Student in Example City"><p>{address} @{handle}</p>'
        response = Response(url, 200, html, {"content-type": "text/html"}, STAMP, "ok")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "out" / "graph.json"

            async def get(transport, target, **kwargs):
                result = response if target == url else Response(target, 404, "", {}, STAMP, "absent")
                return transport.log(result)

            with patch("unincognito.net.Transport.async_get", get), \
                 patch.object(Providers, "async_search", AsyncMock(return_value=(search, [{"url": url}]))), \
                 redirect_stdout(io.StringIO()) as stdout:
                code = main([
                    "--data", str(root / "db"), "scan", "--email", address,
                    "--context", "Example Adult, Example City", "--confirm-consent", "--adult",
                    "--mode", "offline", "--anonymize", "--out", str(output),
                    "--cache", str(root / "receipts"),
                ])
            self.assertEqual(code, 0, stdout.getvalue())
            files = [output, output.parent / "email_discovery_evidence.json",
                     output.parent / "discovered_identities.json"]
            serialized = "\n".join(path.read_text(encoding="utf-8") for path in files) + stdout.getvalue()
            self.assertNotIn(address, serialized)
            self.assertNotIn(quote(address, safe=""), serialized)
            self.assertNotIn(handle, serialized)
            self.assertNotIn("Example Adult", serialized)
            self.assertIn("[redacted]", serialized)
            self.assertIn("[handle-1]", serialized)
            self.assertIn("github.com", serialized)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertTrue(result["anonymized"])
            self.assertEqual(result["discovered_identities"][0]["handle"], "[handle-1]")
            self.assertTrue(any("[handle-1]" in event["url"] for event in result["events"]))
            checkpoints = list((root / "public-runs").rglob("wave-queues.json"))
            self.assertEqual(len(checkpoints), 1)
            for checkpoint in checkpoints:
                self.assertNotIn(handle, checkpoint.read_text())
                self.assertNotIn(address, checkpoint.read_text())

    def test_mapping_is_idempotent_and_covers_encoded_urls(self):
        anonymizer = Anonymizer("Example Adult")
        value = {"handle": "naïve.name", "quote": "Find @naïve.name",
                 "source_url": "https://github.com/" + quote("naïve.name", safe=""),
                 "email": "first@example.org"}
        redacted = anonymizer.redact(value)
        self.assertEqual(redacted["handle"], "[handle-1]")
        self.assertEqual(redacted["quote"], "Find @[handle-1]")
        self.assertEqual(redacted["source_url"], "https://github.com/[handle-1]")
        self.assertEqual(anonymizer.redact(redacted), redacted)
