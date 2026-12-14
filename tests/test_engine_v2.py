import asyncio
import json
import math
import base64
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import httpx

from unincognito.model import Candidate, Evidence, PRIOR_LOG_ODDS, WEIGHTS, canonical, identity, digest, score, source_family
from unincognito.net import Transport, Response
from unincognito.providers import Providers, groq_results
from unincognito.store import Store
from unincognito.engine import Engine
from unincognito.providers import Page
from unincognito.evaluation import metrics


class LogOddsTests(unittest.TestCase):
    def test_search_provider_results_group_by_provider_not_destination(self):
        target='https://linkedin.com/in/synthetic-adult'
        provider='https://api.groq.com/openai/v1/chat/completions'
        first=Evidence('subject:self',target,'seed',provider+'#request-sha256=one',
                       'Search result',digest(b'first provider receipt'),0,
                       group=target,observation_type='search_provider_record')
        second=Evidence('subject:self',target,'seed',provider+'#request-sha256=two',
                        'Another search result',digest(b'second provider receipt'),0,
                        group='https://www.linkedin.com/in/synthetic-adult/',
                        observation_type='search_provider_record')
        direct=Evidence('subject:self',target,'context',target,'Profile quote',
                        digest(b'direct destination receipt'),0,group=target)
        node=Candidate(target,state='ok',evidence=[first,second,direct])
        score(node,{'subject:self':1})
        self.assertEqual(source_family(first.group),'https://groq.com')
        self.assertEqual(source_family(second.group),'https://groq.com')
        self.assertEqual(node.calculation['independent_sources'],2)
        self.assertEqual({entry['family'] for entry in node.calculation['families']},
                         {'https://groq.com',target})
        self.assertAlmostEqual(node.calculation['log_odds'],
                               PRIOR_LOG_ODDS+WEIGHTS['seed']+WEIGHTS['context'])

    def test_provided_seed_is_an_anchor_not_a_confirmed_identity(self):
        node = Candidate("https://github.com/seed", state="ok", provided_seed=True)
        score(node, {})
        self.assertEqual((node.score, node.tier), (1.0, "seed"))
        self.assertIsNone(node.calculation["identity_probability"])
        self.assertIn("not a verified", node.explanation)
        node.state = "absent"
        score(node, {})
        self.assertEqual((node.score, node.tier), (0.0, "rejected"))

    def evidence(self, source, mechanism="proof", hop=1, body="one"):
        return Evidence("subject:self", "https://github.com/test", mechanism, source, "source quotation",
                        digest(body.encode()), hop, hard=True)

    def test_fixed_log_odds_equation_and_exported_ledger(self):
        node = Candidate("https://github.com/test", state="ok", evidence=[
            self.evidence("https://one.example.org", "proof"),
            self.evidence("https://two.example.net", "crosslink", 2, "two")])
        score(node, {"subject:self": .8})
        expected = PRIOR_LOG_ODDS + WEIGHTS["proof"] * .8 + WEIGHTS["crosslink"] * .93 * .8
        self.assertAlmostEqual(node.calculation["log_odds"], expected)
        self.assertAlmostEqual(node.score, 1 / (1 + math.exp(-expected)), places=4)
        self.assertEqual(node.calculation["model"], "log-odds-v1")
        self.assertIn("sigmoid", node.explanation)

    def test_pages_in_one_source_family_do_not_inflate_confidence(self):
        node = Candidate("https://github.com/test", state="ok", evidence=[
            self.evidence("https://person.example.org/about", body="one"),
            self.evidence("https://person.example.org/contact", body="two")])
        score(node, {"subject:self": 1})
        self.assertEqual(node.calculation["independent_sources"], 1)
        self.assertEqual(node.tier, "probable")
        self.assertEqual(node.score, .84)

    def test_regional_and_main_host_are_one_source_family(self):
        node = Candidate('https://bold.pro/my/public', state='ok', evidence=[
            self.evidence('https://in.bold.pro/my/public', 'crosslink', body='regional rendering'),
            self.evidence('https://bold.pro/my/public', 'context', body='main rendering')])
        score(node, {'subject:self':1})
        self.assertEqual(node.calculation['independent_sources'],1)
        self.assertEqual(node.calculation['hard_sources'],1)
        self.assertEqual(node.calculation['log_odds'],1)

    def test_commit_and_profile_aliases_share_family(self):
        self.assertEqual(source_family("https://api.github.com/search/commits?q=author:akshay"),
                         source_family("https://github.com/akshay"))
        self.assertEqual(source_family("https://gitlab.com/api/v4/users?username=akshay"),
                         source_family("https://gitlab.com/akshay"))

    def test_orcid_checksum_x_profile_and_api_are_one_scoring_source(self):
        profile='https://orcid.org/0000-0002-1694-233X'
        api='https://pub.orcid.org/v3.0/0000-0002-1694-233X/person'
        self.assertEqual(source_family(api),profile)
        self.assertEqual(source_family(profile),profile)
        self.assertNotEqual(source_family(api),source_family('https://orcid.org/0000-0002-7319-2192'))
        baseline=Candidate('https://github.com/test',state='ok',evidence=[self.evidence(profile,body='profile rendering')])
        duplicate=Candidate('https://github.com/test',state='ok',evidence=[
            self.evidence(profile,body='profile rendering'),self.evidence(api,body='API rendering')])
        score(baseline,{'subject:self':1});score(duplicate,{'subject:self':1})
        self.assertEqual(duplicate.calculation['independent_sources'],1)
        self.assertEqual(duplicate.calculation['log_odds'],baseline.calculation['log_odds'])
        self.assertEqual(duplicate.score,baseline.score)


class AsyncTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_requests_do_not_exceed_global_budget_after_pacing(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            async def handler(request):
                calls.append(request.url.host)
                return httpx.Response(200, json={"ok": True})
            net = Transport(directory, budget=1)
            net.last = {"one.example.org": time.monotonic(), "two.example.org": time.monotonic()}
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client = client
                with patch("unincognito.net.check_public"):
                    results = await asyncio.gather(net.async_get("https://one.example.org", api=True),
                                                   net.async_get("https://two.example.org", api=True))
            self.assertEqual(len(calls), 1)
            self.assertEqual(net.used, 1)
            self.assertEqual({r.state for r in results}, {"ok", "unknown"})

    async def test_social_and_profile_readme_are_real_parsed_responses(self):
        with tempfile.TemporaryDirectory() as directory:
            net = Transport(directory, "offline")
            text = "[My LinkedIn](https://linkedin.com/in/owned)\nMentor: https://x.com/unrelatedhandle"
            for url, data in [
                ("https://api.github.com/users/owner/social_accounts", [{"provider": "linkedin", "url": "https://linkedin.com/in/owned"}]),
                ("https://api.github.com/repos/owner/owner/readme", {"encoding": "base64", "content": base64.b64encode(text.encode()).decode()})]:
                net.put(Response(url, 200, json.dumps(data), {}, "2026-01-01T00:00:00Z", "ok"))
            with patch.object(net, "_request") as network:
                pages = await Providers(net, "brave").async_profile_content("owner")
                network.assert_not_called()
            self.assertEqual(len(pages), 2)
            self.assertEqual(pages[1].text, text)
            self.assertTrue(any(link[0] == "https://x.com/unrelatedhandle" and not link[2] and 'Mentor:' in link[1] for link in pages[1].links))
            self.assertTrue(any(link[0] == "https://linkedin.com/in/owned" and link[2] for link in pages[1].links))

    async def test_independent_domains_execute_concurrently_with_real_async_client(self):
        with tempfile.TemporaryDirectory() as directory:
            entered, release = [], asyncio.Event()
            async def handler(request):
                entered.append(request.url.host)
                if len(entered) == 2:
                    release.set()
                await asyncio.wait_for(release.wait(), 2)
                return httpx.Response(200, json={"ok": True})
            net = Transport(directory, budget=2)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client = client
                with patch("unincognito.net.check_public"):
                    results = await asyncio.gather(net.async_get("https://one.example.org", api=True),
                                                   net.async_get("https://two.example.org", api=True))
            self.assertEqual(len(entered), 2)
            self.assertTrue(all(result.state == "ok" for result in results))
            self.assertEqual(net.used, 2)

    async def test_403_and_429_are_recorded_as_unknown_access_not_absence(self):
        with tempfile.TemporaryDirectory() as directory:
            async def handler(request):
                return httpx.Response(429 if request.url.host.startswith("limit") else 403,
                                      headers={"Retry-After": "120"}, text="access unavailable")
            net = Transport(directory)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client = client
                with patch("unincognito.net.check_public"):
                    results = await asyncio.gather(net.async_get("https://limit.example.org", api=True),
                                                   net.async_get("https://deny.example.org", api=True))
            self.assertEqual({r.state for r in results}, {"blocked", "rate_limited"})
            self.assertTrue(all(e["state"] != "absent" for e in net.events))

    async def test_provider_cooldown_applies_to_different_queries(self):
        with tempfile.TemporaryDirectory() as directory:
            requests = []
            async def handler(request):
                requests.append(str(request.url))
                return httpx.Response(429, headers={'Retry-After': '120'}, text='quota exhausted')
            net = Transport(directory)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client = client
                with patch('unincognito.net.check_public'):
                    first = await net.async_get('https://limit.example.org/one', api=True)
                    second = await net.async_get('https://limit.example.org/two', api=True)
            self.assertEqual(len(requests), 1)
            self.assertEqual(first.status, 429)
            self.assertEqual(second.state, 'rate_limited')
            self.assertEqual(second.status, 0)
            self.assertIn('no request attempted', second.note)
            # A new transport models a new job or application restart.
            restarted = Transport(directory)
            with patch('unincognito.net.check_public'), patch.object(restarted, '_request') as network:
                third = await restarted.async_get('https://limit.example.org/three', api=True)
                network.assert_not_called()
            self.assertEqual(third.state, 'rate_limited')
            self.assertGreater(int(third.headers['retry-after']), 0)

    async def test_403_explicit_quota_exhaustion_reserves_cooldown_without_rewriting_http_status(self):
        with tempfile.TemporaryDirectory() as directory:
            requests=[]
            async def handler(request):
                requests.append(str(request.url))
                return httpx.Response(403,headers={'x-ratelimit-remaining':'0','Retry-After':'120'},text='quota exhausted')
            net=Transport(directory)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client=client
                with patch('unincognito.net.check_public'):
                    first=await net.async_get('https://quota.example.org/one',api=True)
                    second=await net.async_get('https://quota.example.org/two',api=True)
            self.assertEqual((first.status,first.state),(403,'blocked'))
            self.assertEqual((second.status,second.state),(0,'rate_limited'))
            self.assertEqual(len(requests),1)
            self.assertEqual(net.http_attempts[0]['rate_limit_headers'],{'x-ratelimit-remaining':'0','retry-after':'120'})
            self.assertTrue(net.http_attempts[0]['started_at'])
            self.assertIsNone(net.http_attempts[0]['request_body_sha256'])
            restarted=Transport(directory)
            with patch('unincognito.net.check_public'), patch.object(restarted,'_request') as network:
                third=await restarted.async_get('https://quota.example.org/three',api=True)
                network.assert_not_called()
            self.assertEqual((third.status,third.state),(0,'rate_limited'))

    async def test_attempt_log_records_post_fingerprint_without_request_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            async def handler(request):
                return httpx.Response(200,json={'ok':True},headers={'x-ratelimit-remaining':'4'})
            net=Transport(directory)
            payload={'query':'private-test-marker'}
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client=client
                with patch('unincognito.net.check_public'):
                    result=await net.async_post_json('https://search.example.org',payload)
            event=net.http_attempts[0]
            self.assertEqual(event['request_body_sha256'],digest(result.request_body.encode()))
            self.assertNotIn('private-test-marker',json.dumps(event))
            self.assertEqual(event['rate_limit_headers'],{'x-ratelimit-remaining':'4'})
            self.assertTrue(event['started_at']);self.assertTrue(event['fetched_at'])

    async def test_real_public_search_adapter_parses_platform_user_results(self):
        with tempfile.TemporaryDirectory() as directory:
            async def handler(request):
                if request.url.host == "api.github.com":
                    return httpx.Response(200, json={"items": [{"login": "unrelated", "type": "User", "html_url": "https://github.com/unrelated"}]})
                return httpx.Response(200, json=[{"username": "another", "name": "Person", "web_url": "https://gitlab.com/another"}])
            net = Transport(directory)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                net.client = client
                with patch("unincognito.net.check_public"):
                    results = await Providers(net, "groq").async_discover("Person")
            self.assertEqual({url for url, _, _ in results}, {"https://github.com/unrelated", "https://gitlab.com/another"})


class IntakeTests(unittest.TestCase):
    def test_medium_followers_view_is_normalized_to_the_public_account(self):
        url = canonical("https://medium.com/@public.handle06/followers")
        self.assertEqual(url, "https://medium.com/@public.handle06")
        self.assertEqual(identity(url), ("medium", "public.handle06"))
        self.assertEqual(source_family(url+"/about"), url)

    def test_compact_name_handle_can_be_probed_when_the_page_is_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "db")
            store.confirm("self", "Consenting Adult", {}, True, True)
            engine = Engine(store, "self", Path(directory) / "cache", "offline")
            response = Response("https://search.example.org", 200, "Medium", {}, "2026-01-01T00:00:00Z", "ok")
            node = engine.add("https://medium.com/@consentingadult06/followers", engine.root, "seed", response, "Medium", 0)
            page = Page(node.url, Response(node.url, 403, "Forbidden", {}, "2026-01-01T00:00:00Z", "blocked"))
            with patch.object(engine, "async_probe_handle") as probe:
                engine.expand(node, page)
                probe.assert_awaited_once()

    def test_unrelated_search_hit_does_not_fan_out_to_other_platforms(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "db")
            store.confirm("self", "Consenting Adult", {}, True, True)
            engine = Engine(store, "self", Path(directory) / "cache", "offline")
            response = Response("https://search.example.org", 200, "Another Person", {}, "2026-01-01T00:00:00Z", "ok")
            node = engine.add("https://linkedin.com/in/another-person", engine.root, "seed", response, "Another Person", 0)
            page = Page(node.url, Response(node.url, 403, "Forbidden", {}, "2026-01-01T00:00:00Z", "blocked"))
            with patch.object(engine, "async_probe_handle") as probe:
                engine.expand(node, page)
                probe.assert_not_called()
            self.assertTrue(any("no target-name" in note for note in engine.notes))

    def test_provided_accounts_are_not_counted_as_newly_discovered_or_missed(self):
        run = {"subject_id":"test", "subject_name":"Consenting Adult", "state":"complete",
               "graph":{"nodes":[{"url":"https://github.com/knownseed", "provided_seed":True, "state":"ok", "tier":"seed"},
                                  {"url":"https://github.com/discovered", "state":"ok", "tier":"probable"}]},
               "events":[], "notes":[], "proof_failures":[]}
        truth = {"subjects":{"test":{"accounts":["https://github.com/knownseed", "https://github.com/discovered"]}}}
        result = metrics([run], truth)
        self.assertEqual((result["recovered"], result["true_accounts"]), (1,1))
        self.assertEqual(result["non_obvious_total"], 1)
        self.assertEqual(result["cases"][0]["provided_seeds"], ["https://github.com/knownseed"])

    def test_profile_first_walk_follows_links_without_searching_url_as_name(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            store = Store(directory / "db")
            seed = "https://person.example.org"
            store.confirm("profile-first", seed, {"occupation":"Student"}, True, True, seed_profiles=[seed])
            engine = Engine(store, "profile-first", directory / "cache", "offline")
            responses = [
                (seed, '<a rel="me" href="https://github.com/unrelatedhandle">My GitHub</a>', "text/html"),
                ("https://api.github.com/users/unrelatedhandle", json.dumps({"login":"unrelatedhandle","type":"User","name":"Public Person","bio":"Student","blog":"https://another.example.org"}), "application/json"),
                ("https://another.example.org", '<p>Public personal site</p>', "text/html")]
            for url, body, mime in responses:
                engine.net.put(Response(url, 200, body, {"content-type":mime}, "2026-01-01T00:00:00Z", "ok"))
            with patch.object(engine.providers, "async_discover") as discover, \
                 patch("httpx.AsyncClient.send", side_effect=AssertionError("offline attempted network")):
                run = engine.run()
                discover.assert_not_called()
            nodes = {n["url"]: n for n in run["graph"]["nodes"]}
            self.assertEqual(nodes[seed]["tier"], "seed")
            self.assertEqual(nodes["https://github.com/unrelatedhandle"]["hop"], 1)
            self.assertEqual(nodes["https://another.example.org"]["hop"], 2)
            self.assertTrue(any(e["parent"] == seed and e["target"] == "https://github.com/unrelatedhandle" for e in run["graph"]["edges"]))

    def test_name_only_search_intake_accepts_optional_context(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            record = store.confirm("name-only", "Consenting Adult", {}, True, True,self_owned=True)
            self.assertEqual(record["context"], {})
            self.assertEqual(store.authorize("name-only", "live")["name"], "Consenting Adult")

    def test_name_only_search_still_requires_consent_and_adult_attestation(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            with self.assertRaises(PermissionError):
                store.confirm("no-consent", "Consenting Adult", {}, False, True)
            with self.assertRaises(ValueError):
                store.confirm("no-adult", "Consenting Adult", {}, True, False)
            self.assertEqual(store.subjects(), [])

    def test_directory_neighbors_and_site_navigation_are_not_identity_pivots(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            store.confirm("self", "Person", {"city": "Thane"}, True, True)
            engine = Engine(store, "self", Path(directory) / "cache", "offline")
            node = Candidate("https://directory.example.org/profile/person", state="ok")
            response = Response(node.url, 200, "Directory content", {}, "2026-01-01T00:00:00Z", "ok")
            page = Page(node.url, response, links=[
                ("https://directory.example.org/profile/another", "Another person", False),
                ("https://directory.example.org/pricing", "Pricing", False),
                ("https://github.com/owned", "My GitHub", True)])
            engine.add_page_links(node, page)
            self.assertEqual(set(engine.nodes), {"https://github.com/owned"})

    def test_operator_confirmation_is_recorded_and_enforced(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(directory)
            with self.assertRaises(PermissionError):
                store.confirm("self", "Person", {"city": "Thane"}, False, True)
            record = store.confirm("self", "Person", {"city": "Thane"}, True, True,self_owned=True)
            self.assertEqual(record["consent_method"], "operator-confirmation")
            self.assertEqual(store.authorize("self", "live")["id"], "self")
            store.revoke("self")
            with self.assertRaises(PermissionError):
                store.authorize("self", "live")

    def test_owned_seed_profile_is_separate_from_ground_truth(self):
        with tempfile.TemporaryDirectory() as directory:
            record = Store(directory).confirm("self", "Person", {}, True, True,
                                               seed_profiles=["https://github.com/owned"])
            self.assertEqual(record["seed_profiles"], ["https://github.com/owned"])
            self.assertNotIn("accounts", record)

    def test_malformed_tool_records_cannot_crash_or_create_accounts(self):
        response = Response("https://api.groq.com", 200, json.dumps({"choices": [{"message": {"executed_tools": None}}]}), {}, "2026-01-01T00:00:00Z", "ok")
        self.assertEqual(groq_results(response), [])
        self.assertEqual(response.state, "malformed")


if __name__ == "__main__":
    unittest.main()
