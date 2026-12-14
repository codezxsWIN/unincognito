"""Synthetic public API contracts; actual own-seed requests are separate proof."""
import asyncio,base64,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
from unincognito.engine import Engine
from unincognito.net import Response,Transport
from unincognito.providers import Providers,Page,github_readme_text,readme_link_records
from unincognito.store import Store

STAMP='2026-11-17T00:00:00+00:00'
LIST='https://api.github.com/users/owner/repos?type=owner&sort=updated&direction=desc&per_page=30'

def repo(name='project',**changes):
    data=dict(name=name,full_name='owner/'+name,html_url='https://github.com/owner/'+name,
        owner=dict(login='owner',type='User'),private=False,fork=False,archived=False)
    data.update(changes);return data

def readme(text,name='project',**changes):
    raw=text.encode();blob=b'blob '+str(len(raw)).encode()+b'\0'+raw
    data=dict(type='file',encoding='base64',content=base64.b64encode(raw).decode(),sha=hashlib.sha1(blob).hexdigest(),
        html_url='https://github.com/owner/'+name+'/blob/main/README.md')
    data.update(changes);return data

def put(net,url,data,status=200,state=None):
    net.put(Response(url,status,json.dumps(data),{'content-type':'application/json'},STAMP,state or ('ok' if status==200 else 'absent' if status==404 else 'rate_limited' if status==429 else 'blocked')))

class GithubRepositoryContentTests(unittest.TestCase):
    def test_first_person_heading_binds_following_url_and_preserves_both_lines(self):
        links=readme_link_records('## My Twitter: \nhttps://x.com/example_alias\n\n## Credits\nhttps://github.com/unrelated')
        self.assertEqual(links[0],('https://x.com/example_alias','My Twitter:\nhttps://x.com/example_alias',True))
        self.assertFalse(links[1][2])

    def test_deep_mode_paginates_and_reads_more_than_three_owned_readmes_including_archived(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            base=LIST.replace('per_page=30','per_page=100')
            put(net,base+'&page=1',[repo('one'),repo('two'),repo('three'),repo('four',archived=True)] +
                [repo('fork'+str(i),fork=True) for i in range(96)])
            put(net,base+'&page=2',[repo('five',homepage='https://owner.example.org/')])
            for name in ('one','two','three','four','five'):
                put(net,'https://api.github.com/repos/owner/'+name+'/readme',readme('[My blog](https://owner.example.org/)\n[Credits](https://github.com/other)',name))
            streamed=[]
            pages=asyncio.run(Providers(net).async_repository_content('owner',deep=True,on_page=streamed.append))
            self.assertEqual(pages,streamed)
            self.assertEqual(len(pages),7)
            self.assertEqual(sum(page.raw['content_kind']=='repository_readme' for page in pages),5)
            self.assertEqual(pages[1].raw['inventory_complete'],True)
            self.assertEqual(pages[1].links[0][0],'https://owner.example.org/')
            self.assertTrue(any(link[0]=='https://github.com/other' and link[2] is False for link in pages[-1].links))

    def test_readme_images_do_not_become_account_links_but_linked_badges_keep_destination(self):
        text=('![Python](https://img.shields.io/badge/Python-000?logo=python)\n'
              '[![LinkedIn](https://img.shields.io/badge/LinkedIn-000)](https://linkedin.com/in/person)\n'
              '<img src="https://assets.example.org/picture.png">\n'
              'Avatar: https://assets.example.org/person.webp?width=400\n'
              '[My website](https://person.example.org/)')
        links=readme_link_records(text)
        self.assertEqual([link[0] for link in links],['https://linkedin.com/in/person','https://person.example.org/'])
        self.assertTrue(links[-1][2])

    def test_profile_readme_badges_never_become_graph_nodes(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);store=Store(root/'db')
            store.confirm('self','Example Adult',{'college':'Example College'},True,True,seed_profiles=['https://github.com/owner'])
            engine=Engine(store,'self',root/'cache','offline',disabled=('handle','email','proof','domain'))
            response=Response('https://api.github.com/users/owner',200,'{"login":"owner"}',{},STAMP,'ok')
            node=engine.add('https://github.com/owner',engine.root,'seed',response,'owned seed',0);node.provided_seed=True
            page=Page(node.url,response,name='Example Adult');engine.pages[node.url]=page
            put(engine.net,'https://api.github.com/users/owner/social_accounts',[])
            put(engine.net,'https://api.github.com/repos/owner/owner/readme',readme(
                '[![LinkedIn](https://img.shields.io/badge/LinkedIn-000)](https://linkedin.com/in/person)\n'
                '[My website](https://person.example.org/)','owner'))
            put(engine.net,LIST,[])
            asyncio.run(engine.async_expand(node,page))
            self.assertIn('https://linkedin.com/in/person',engine.nodes)
            self.assertIn('https://person.example.org',engine.nodes)
            self.assertFalse(any('shields.io' in url for url in engine.nodes))

    def test_owned_original_readme_retains_source_and_separates_self_links_from_credits(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline')
            put(net,LIST,[repo(),repo('fork',fork=True),repo('private',private=True),repo('archived',archived=True),
                repo('other',owner=dict(login='other',type='User')),repo('org',owner=dict(login='owner',type='Organization')),repo('bad',full_name=12)])
            text='[My Medium](https://medium.com/@ownedalias)\nCredit: [Mentor](https://github.com/someoneelse)'
            endpoint='https://api.github.com/repos/owner/project/readme';put(net,endpoint,readme(text))
            pages=asyncio.run(Providers(net).async_repository_content('owner'))
            self.assertEqual(len(pages),2);self.assertEqual(len(net.events),2);self.assertEqual(net.http_attempts,[])
            document=pages[1]
            self.assertEqual(document.response.url,endpoint);self.assertEqual(document.text,text)
            self.assertEqual(document.links,[('https://medium.com/@ownedalias','[My Medium](https://medium.com/@ownedalias)',True)])
            self.assertEqual(len(document.raw['published_links']),2)
            self.assertFalse(document.raw['context_is_biographical'])
            self.assertEqual(document.response.body_hash,hashlib.sha256(document.response.body.encode()).hexdigest())

    def test_readme_limit_avoids_duplicate_profile_readme_and_unrequested_repositories(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');put(net,LIST,[repo('owner')]+[repo(str(i)) for i in range(4)])
            for i in range(4):put(net,'https://api.github.com/repos/owner/'+str(i)+'/readme',readme('project '+str(i),str(i)))
            pages=asyncio.run(Providers(net).async_repository_content('owner'))
            self.assertEqual(len(pages),4);self.assertEqual(len(net.events),4)
            self.assertFalse(any('/owner/owner/readme' in event['url'] or '/owner/3/readme' in event['url'] for event in net.events))

    def test_wrong_repository_binding_and_access_failures_never_create_a_document(self):
        for status,state in ((403,'blocked'),(429,'rate_limited')):
            with self.subTest(status=status),tempfile.TemporaryDirectory() as folder:
                net=Transport(folder,'offline');put(net,LIST,{},status,state)
                self.assertEqual(asyncio.run(Providers(net).async_repository_content('owner')),[])
                self.assertEqual(net.events[0]['state'],state)
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'offline');put(net,LIST,[repo()])
            put(net,'https://api.github.com/repos/owner/project/readme',readme('wrong',html_url='https://github.com/someone/project/blob/main/README.md'))
            self.assertEqual(len(asyncio.run(Providers(net).async_repository_content('owner'))),1)
            self.assertEqual(net.events[-1]['state'],'unknown')

    def test_strict_base64_blob_integrity_and_limits(self):
        valid=readme('UTF-8 café');valid['content']='\n'+valid['content']+'\n'
        self.assertEqual(github_readme_text(valid),'UTF-8 café')
        for data in (readme('x',content='@@@@'),readme('x',sha='0'*40),readme('x',content=base64.b64encode(b'\xff').decode())):
            with self.subTest(data=data),self.assertRaises((ValueError,UnicodeError)):github_readme_text(data)
        with self.assertRaises(OverflowError):github_readme_text(readme('x'*100001))

    def test_live_parse_failure_is_persisted_with_the_original_http_status_and_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            net=Transport(folder,'live',max_attempts=1)
            bad=readme('x',content='@@@@');endpoint='https://api.github.com/repos/owner/project/readme'
            request=AsyncMock(side_effect=[(200,{'content-type':'application/json'},json.dumps([repo()]).encode()),
                (200,{'content-type':'application/json'},json.dumps(bad).encode())])
            with patch('unincognito.net.check_public'),patch.object(net,'_request',request):
                pages=asyncio.run(Providers(net).async_repository_content('owner'))
            self.assertEqual(len(pages),1);self.assertEqual(net.cached(endpoint).state,'malformed')
            self.assertEqual(net.cached(endpoint).status,200)
            self.assertEqual(net.cached(endpoint).body_hash,hashlib.sha256(json.dumps(bad).encode()).hexdigest())

    def test_project_context_is_not_promoted_to_personal_biography(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);store=Store(root/'db')
            store.confirm('self','Example Adult',{'college':'Example College'},True,True,seed_profiles=['https://github.com/owner'])
            engine=Engine(store,'self',root/'cache','offline',disabled=('handle','email','proof','domain'))
            response=Response('https://api.github.com/users/owner',200,'{"login":"owner"}',{},STAMP,'ok')
            node=engine.add('https://github.com/owner',engine.root,'seed',response,'owned seed',0);node.provided_seed=True
            page=Page(node.url,response,name='Example Adult');engine.pages[node.url]=page
            put(engine.net,'https://api.github.com/users/owner/social_accounts',[])
            put(engine.net,'https://api.github.com/repos/owner/owner/readme',{},404)
            put(engine.net,LIST,[repo()]);put(engine.net,'https://api.github.com/repos/owner/project/readme',readme(
                'Example College software project\n[My Medium](https://medium.com/@ownedalias)\nCredit: https://github.com/mentor'))
            asyncio.run(engine.async_expand(node,page))
            self.assertFalse(any(e.mechanism=='context' for e in node.evidence))
            self.assertIn('https://medium.com/@ownedalias',engine.nodes);self.assertNotIn('https://github.com/mentor',engine.nodes)
            document=engine.evidence_pages['https://github.com/owner/project/blob/main/README.md']
            self.assertEqual(document['retrieval'],'GitHub public API');self.assertFalse(document['destination_fetched'])
            self.assertEqual(engine.net.http_attempts,[])
