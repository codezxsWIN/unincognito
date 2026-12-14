import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from unincognito.email_search import search_email
from unincognito.model import graph_dict
from unincognito.namesake import check_namesake, html_profile_fields
from unincognito.net import Response
from unincognito.wave2_search import discovered_candidates


SUBJECT = {"name": "Akshay Damle", "context": {
    "city": "Thane", "employer": "Anix AI", "college": "NMIMS", "occupation": "student"
}}
STAMP = "2026-12-09T08:00:00+00:00"


def page(company=None, location=None, bio=None):
    person = {"@type": "Person", "name": "Akshay Damle", "url": "https://github.com/akamoha"}
    if company:
        person["worksFor"] = {"name": company}
    if location:
        person["address"] = {"addressLocality": location}
    if bio:
        person["description"] = bio
    return '<script type="application/ld+json">' + json.dumps(person) + "</script>"


class PublicNamesakeTests(unittest.IsolatedAsyncioTestCase):
    def check(self, body):
        values = html_profile_fields(body, "https://github.com/akamoha")
        return check_namesake(values, SUBJECT, source_url="https://github.com/akamoha",
                              source_hash="a" * 64, fetched_at=STAMP)

    def test_exact_name_with_missing_context_stays_visible_and_unexpanded(self):
        result = self.check(page())
        self.assertEqual(result["decision"], "possible_namesake")
        self.assertTrue(result["name_match"])
        self.assertEqual(result["tokens_found"], [])
        self.assertIn("company", result["fields_missing"])
        self.assertEqual(result["at"], STAMP)

    def test_two_stated_context_conflicts_exclude_akamoha_style_profile(self):
        result = self.check(page(company="JPMorgan", location="Bengaluru", bio="Student"))
        self.assertEqual(result["decision"], "excluded")
        self.assertEqual({item["subject_field"] for item in result["tokens_conflicting"]},
                         {"city", "employer"})
        self.assertEqual(result["fields_values"]["company"], "JPMorgan")

    def test_one_conflict_remains_possible_and_matching_context_is_expandable(self):
        self.assertEqual(self.check(page(location="Bengaluru"))["decision"], "possible_namesake")
        result = self.check(page(bio="Student at NMIMS"))
        self.assertEqual(result["decision"], "confirmed_by_context")
        self.assertEqual(result["tokens_found"], ["nmims", "student"])
        self.assertIsNone(result["identity_probability"])

    def test_article_author_is_not_used_as_profile_context(self):
        body = json.dumps({"@type": "Article", "author": {
            "@type": "Person", "name": "Akshay Damle", "description": "NMIMS student"
        }})
        result = self.check('<script type="application/ld+json">' + body + "</script>")
        self.assertEqual(result["decision"], "possible_namesake")
        self.assertEqual(result["tokens_found"], [])

    async def test_email_search_records_gate_and_withholds_namesake_handles_from_wave(self):
        address = "subject@example.org"
        url = "https://github.com/akamoha"
        body = page(company="JPMorgan", location="Bengaluru") + f"<p>{address} @other_alias</p>"
        response = Response(url, 200, body, {"content-type": "text/html"}, STAMP, "ok")
        search = Response("https://search.example/results", 200, "{}", {}, STAMP, "ok")
        providers = SimpleNamespace(
            net=SimpleNamespace(async_get=AsyncMock(return_value=response),
                                exhaustion_reason=Mock(return_value="")),
            async_search=AsyncMock(return_value=(search, [{"url": url}])),
        )
        rows = await search_email(address, providers, subject=SUBJECT)
        check = next(row for row in rows if row["type"] == "namesake_check")
        self.assertEqual(check["decision"], "excluded")
        self.assertEqual(discovered_candidates(rows), [])
        graph = graph_dict({}, public_seed={"url": "subject:test", "kind": "email_seed"},
                           public_evidence=rows)
        node = next(node for node in graph["nodes"] if node["url"] == url)
        self.assertEqual(node["namesake_status"], "excluded")
        self.assertNotIn("other_alias", [node["handle"] for node in graph["nodes"]])
