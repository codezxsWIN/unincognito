import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.providers import Page
from unincognito.store import Store


class CandidateReviewTests(unittest.TestCase):
    def test_live_engine_defaults_to_expansion_and_missing_brief_refuses_before_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.confirm('self','Consenting Adult',{'college':'Example College'},True,True,self_owned=True)
            with patch('unincognito.engine.Transport') as transport,self.assertRaises(ValueError):
                Engine(store,'self',root/'cache','live')
            transport.assert_not_called()
            store.confirm('self','Consenting Adult',{'college':'Example College','occupation':'Student'},True,True,self_owned=True)
            engine=Engine(store,'self',root/'cache','live')
            self.assertFalse(engine.review_only);self.assertFalse(engine.review_flow)

    def prepare(self,directory):
        root=Path(directory);store=Store(root/'db')
        store.confirm('self','Alex Common',{'occupation':'Student','college':'Example College','city':'Example City'},True,True)
        engine=Engine(store,'self',root/'cache','offline',review_only=True)
        receipt=Response('https://search.example.org',200,'indexed student and doctor results',{},'2026-11-15','ok')
        engine.net.put(receipt)
        student='https://github.com/studentalias';doctor='https://clinic.example.org/doctor/alex-common'
        hits=[{'url':student,'title':'Alex Common - Student at Example College'},
              {'url':doctor,'title':'Dr Alex Common - Consultant physician'}]
        with patch.object(engine.providers,'async_discover',AsyncMock(return_value=[])),patch.object(engine.providers,'async_search',AsyncMock(return_value=(receipt,hits))) as searches,patch.object(engine.providers,'async_profile',AsyncMock()) as profiles,patch.object(engine.providers,'async_read_public_page',AsyncMock()) as reader:
            result=engine.run()
        profiles.assert_not_awaited();reader.assert_not_awaited()
        self.assertEqual(result['state'],'awaiting-review')
        self.assertEqual(searches.await_args_list[0].args[0],'"Alex Common" "Example College" "Student"')
        self.assertEqual(len(searches.await_args_list),2)
        self.assertTrue(all(n['operator_decision']=='needs_review' for n in result['graph']['nodes']))
        result['run_id']='saved-shortlist'
        return store,root,result,student,doctor

    def test_shortlist_does_not_fetch_a_doctor_or_student_before_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:self.prepare(directory)

    def test_only_approved_profile_is_requested_and_doctor_is_excluded_without_absence_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,student,doctor=self.prepare(directory)
            resume=Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=[student],disabled=('handle','email','proof','domain','crosslink'))
            fields={'login':'studentalias','type':'User','name':'Alex Common','bio':'Student Example College',
                    'company':None,'location':None,'blog':''}
            page=Page(student,Response('https://api.github.com/users/studentalias',200,json.dumps(fields),{},'2026-11-15','ok'),
                      name='Alex Common',text='Student Example College',raw=fields)
            with patch.object(resume.providers,'async_profile',AsyncMock(return_value=page)) as profiles,patch.object(resume.providers,'async_search',AsyncMock()) as searches:
                result=resume.run()
            profiles.assert_awaited_once_with(student);searches.assert_not_awaited()
            skipped=next(n for n in result['graph']['nodes'] if n['url']==doctor)
            self.assertEqual(skipped['operator_decision'],'excluded')
            self.assertEqual(skipped['tier'],'rejected');self.assertEqual(skipped['score'],0)
            self.assertNotEqual(skipped['state'],'absent')
            self.assertEqual(result['review_of'],'saved-shortlist')
            self.assertTrue(previous['state']=='awaiting-review')

    def test_rejecting_all_profiles_makes_zero_followup_provider_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,student,doctor=self.prepare(directory)
            resume=Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=[])
            with patch.object(resume.providers,'async_profile',AsyncMock()) as profiles,patch.object(resume.providers,'async_search',AsyncMock()) as search,patch.object(resume.providers,'async_read_public_page',AsyncMock()) as reader:
                result=resume.run()
            profiles.assert_not_awaited();search.assert_not_awaited();reader.assert_not_awaited()
            self.assertEqual(result['phase_requests'],0)
            self.assertIn('skipped by the operator',result['warning'])

    def test_foreign_profile_and_changed_consent_are_rejected_before_network(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,student,doctor=self.prepare(directory)
            with self.assertRaises(ValueError):Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=['https://github.com/not-in-shortlist'])
            changed=copy.deepcopy(previous);changed['consent_sha256']='0'*64
            with self.assertRaises(PermissionError):Engine(store,'self',root/'cache','offline',review_from=changed,approved_urls=[student])
            with self.assertRaises(ValueError):Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=[student],occupation='Physician')

    def test_approval_does_not_add_identity_evidence_or_increase_support(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,student,doctor=self.prepare(directory)
            resume=Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=[student])
            node=resume.nodes[student]
            before=next(n for n in previous['graph']['nodes'] if n['url']==student)
            resume.recalculate()
            self.assertEqual(node.score,before['score']);self.assertEqual(len(node.evidence),len(before['evidence']))

    def test_approved_profile_handle_probes_do_not_claim_absent_accounts(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,student,doctor=self.prepare(directory)
            resume=Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=[student])
            node=resume.nodes[student]
            receipt=Response(student,200,'studentAlias',{},'2026-11-15','ok')
            resume.pages[node.url]=Page(student,receipt)
            async def absent(url):
                return Page(url,Response(url,404,'not found',{},'2026-11-15','absent'))
            with patch.object(resume.providers,'async_search',AsyncMock(return_value=(receipt,[]))),patch.object(resume.providers,'async_profile',AsyncMock(side_effect=absent)) as profiles:
                resume.probe_handle(node)
            self.assertGreater(profiles.await_count,30)
            self.assertTrue(any(p['state']=='absent' for p in resume.platform_probes))
            self.assertFalse(any(n.url!=student and n.state=='ok' for n in resume.nodes.values()))

    def test_review_continuation_does_not_reset_request_or_active_time_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,student,doctor=self.prepare(directory)
            previous['limits']['requests']=100
            previous['requests']=98;previous['elapsed_seconds']=50
            resumed=Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=[student])
            self.assertEqual(resumed.net.budget,2)
            result=resumed.result()
            self.assertEqual(result['requests'],98)
            self.assertEqual(result['limits']['requests'],100)
            self.assertGreaterEqual(result['elapsed_seconds'],50)

    def test_review_preserves_original_larger_budget_with_default_constructor(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,student,doctor=self.prepare(directory)
            previous['requests']=108;previous['elapsed_seconds']=96
            previous['limits']['requests']=200
            resumed=Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=[student])
            self.assertEqual(resumed.request_limit,200)
            self.assertEqual(resumed.net.budget,92)
            self.assertEqual(resumed.result()['limits']['requests'],200)
            self.assertEqual(resumed.result()['requests'],108)

    def test_prior_http_attempts_survive_multiple_review_phases(self):
        with tempfile.TemporaryDirectory() as directory:
            store,root,previous,student,doctor=self.prepare(directory)
            previous['requests']=98;previous['elapsed_seconds']=50
            # Synthetic saved observations: the count deliberately exceeds
            # the surviving records, so the test does not claim a full log.
            previous['http_attempts']=[
                dict(method='GET',url='https://one.example.org/',status=200,
                     fetched_at='2026-01-01T00:00:01Z'),
                dict(method='GET',url='https://two.example.org/',status=429,
                     fetched_at='2026-01-01T00:00:02Z',carried_from_run='earlier-run')]
            original=copy.deepcopy(previous['http_attempts'])
            resumed=Engine(store,'self',root/'cache','offline',review_from=previous,approved_urls=[student])
            initial=resumed.result()
            self.assertEqual(initial['requests'],98)
            self.assertEqual(initial['phase_requests'],0)
            self.assertEqual(len(initial['http_attempts']),2)
            self.assertEqual(initial['http_attempts'][0]['carried_from_run'],'saved-shortlist')
            self.assertEqual(initial['http_attempts'][1]['carried_from_run'],'earlier-run')
            self.assertEqual(previous['http_attempts'],original)

            # Simulate one fresh attempt and a subsequent saved shortlist.
            resumed.net.http_attempts.append(dict(method='GET',url='https://three.example.org/',status=403,
                                                  fetched_at='2026-01-01T00:00:03Z'))
            resumed.net.used=1
            next_review=resumed.result()
            next_review.update(state='awaiting-review',run_id='second-shortlist')
            node=next(n for n in next_review['graph']['nodes'] if n['url']==doctor)
            node['operator_decision']='needs_review'
            second=Engine(store,'self',root/'cache','offline',review_from=next_review,approved_urls=[doctor])
            final=second.result()
            self.assertEqual(final['requests'],99)
            self.assertEqual(final['phase_requests'],0)
            self.assertEqual([a['status'] for a in final['http_attempts']],[200,429,403])
            self.assertEqual([a['carried_from_run'] for a in final['http_attempts']],
                             ['saved-shortlist','earlier-run','second-shortlist'])
            self.assertEqual([a['fetched_at'] for a in final['http_attempts']],
                             ['2026-01-01T00:00:01Z','2026-01-01T00:00:02Z','2026-01-01T00:00:03Z'])
