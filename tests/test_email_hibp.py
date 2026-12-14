"""HTTP contract tests for the public HIBP breach channel."""
import hashlib
import json
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, call, patch

import httpx

from unincognito.email_hibp import check_hibp


ADDRESS = "research.subject@example.org"
KEY = "a" * 32


def breach(name="GitHub", domain="github.com"):
    return {
        "Name": name,
        "Title": name + " incident",
        "Domain": domain,
        "BreachDate": "2020-02-03",
        "DataClasses": ["Email addresses", "Names"],
        "Description": "Unused vendor HTML",
    }


class HibpChannelTests(unittest.IsolatedAsyncioTestCase):
    async def request(self, responses, key=KEY):
        requests = []
        pending = iter(responses)

        def respond(request):
            requests.append(request)
            return next(pending)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as session:
            rows = await check_hibp(ADDRESS, key, session)
        return rows, requests

    def assert_private_output(self, rows):
        serialized = json.dumps(rows)
        self.assertNotIn(ADDRESS, serialized)
        self.assertNotIn(KEY, serialized)
        for row in rows:
            self.assertEqual(row["email_sha256"], hashlib.sha256(ADDRESS.encode()).hexdigest())
            self.assertIsNotNone(datetime.fromisoformat(row["fetched_at"]))

    async def test_five_breaches_include_metadata_platform_and_quotes(self):
        breaches = [breach()] + [breach(f"Site{i}", f"site{i}.example") for i in range(4)]
        rows, requests = await self.request([httpx.Response(200, json=breaches)])
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.host, "haveibeenpwned.com")
        self.assertEqual(requests[0].url.path, "/api/v3/breachedaccount/" + ADDRESS)
        self.assertEqual(requests[0].url.params["truncateResponse"], "false")
        self.assertEqual(requests[0].headers["hibp-api-key"], KEY)
        self.assertIn("unincognito", requests[0].headers["user-agent"])
        for row, record in zip(rows, breaches):
            self.assertEqual(row["type"], "hibp_breach")
            self.assertEqual(row["method"], "hibp")
            self.assertEqual(row["site"], record["Domain"])
            self.assertEqual(row["breach_date"], record["BreachDate"])
            self.assertEqual(row["data_classes"], record["DataClasses"])
            self.assertEqual(row["confidence"], "medium")
            self.assertEqual(row["quote"], f"Breach {record['Title']} (2020-02-03) exposed Email addresses, Names")
            self.assertEqual(row["source_url"], "https://haveibeenpwned.com/PwnedWebsites#" + record["Name"])
            self.assertNotIn("Description", row)
        self.assertEqual(rows[0]["platform"], "GitHub")
        self.assertIsNone(rows[1]["platform"])
        self.assert_private_output(rows)

    async def test_404_emits_result(self):
        rows, requests = await self.request([httpx.Response(404)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["type"], "hibp_not_in_breaches")
        self.assertEqual(rows[0]["evidence"], "HIBP returned 404 for this email")
        self.assertEqual(rows[0]["http_status"], 404)
        self.assertIsNone(rows[0]["site"])
        self.assertEqual(len(requests), 1)
        self.assert_private_output(rows)

    async def test_401_disables_channel_after_one_request(self):
        rows, requests = await self.request([httpx.Response(401, text="Invalid key " + KEY)])
        self.assertEqual(rows[0]["type"], "hibp_key_invalid")
        self.assertEqual(len(requests), 1)
        self.assert_private_output(rows)

    async def test_missing_key_makes_no_request(self):
        with patch.dict("os.environ", {}, clear=True):
            rows, requests = await self.request([], key=None)
        self.assertEqual(rows[0]["type"], "hibp_key_missing")
        self.assertEqual(requests, [])
        self.assert_private_output(rows)

    async def test_environment_key_is_used(self):
        with patch.dict("os.environ", {"HIBP_API_KEY": KEY}):
            rows, requests = await self.request([httpx.Response(404)], key=None)
        self.assertEqual(requests[0].headers["hibp-api-key"], KEY)
        self.assertEqual(rows[0]["type"], "hibp_not_in_breaches")

    async def test_429_then_success_retries_with_backoff(self):
        with patch("unincognito.email_hibp.asyncio.sleep", new_callable=AsyncMock) as sleep:
            rows, requests = await self.request([
                httpx.Response(429),
                httpx.Response(429, headers={"retry-after": "3"}),
                httpx.Response(200, json=[breach()]),
            ])
        self.assertEqual(rows[0]["type"], "hibp_breach")
        self.assertEqual(len(requests), 3)
        self.assertEqual(sleep.await_args_list, [call(1.5), call(3.0)])

    async def test_429_stops_after_three_retries(self):
        with patch("unincognito.email_hibp.asyncio.sleep", new_callable=AsyncMock) as sleep:
            rows, requests = await self.request([httpx.Response(429) for _ in range(4)])
        self.assertEqual(len(requests), 4)
        self.assertEqual(sleep.await_count, 3)
        self.assertEqual(rows[0]["type"], "hibp_rate_limited")
        self.assert_private_output(rows)

    async def test_malformed_record_emits_parse_failure(self):
        malformed = breach()
        malformed["DataClasses"] = "Email addresses"
        rows, requests = await self.request([httpx.Response(200, json=[malformed])])
        self.assertEqual(rows[0]["type"], "hibp_parse_failure")
        self.assertEqual(len(requests), 1)
        self.assert_private_output(rows)

    async def test_redirect_does_not_forward_credentials(self):
        rows, requests = await self.request([
            httpx.Response(302, headers={"location": "https://other.example/collect"})
        ])
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.host, "haveibeenpwned.com")
        self.assertEqual(rows[0]["type"], "hibp_request_failed")
        self.assertEqual(rows[0]["http_status"], 302)
        self.assert_private_output(rows)
