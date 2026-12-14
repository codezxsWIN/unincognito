"""Source paths retain their depth when search also proposes a destination."""
import tempfile
import unittest
from pathlib import Path

from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.store import Store


class DiscoveryDepthTests(unittest.TestCase):
    def make_engine(self, root):
        store=Store(root/'db')
        store.confirm('s','Synthetic Person',{'occupation':'Student'},True,True,
                      seed_profiles=['https://github.com/synthetic'])
        engine=Engine(store,'s',root/'cache','offline',max_hops=2)
        response=Response('https://api.github.com/users/synthetic',200,'profile',{},'2026-01-01T00:00:00Z','ok')
        seed=engine.add('https://github.com/synthetic',engine.root,'seed',response,'provided seed',0)
        seed.provided_seed=True
        return engine,seed

    def search(self,engine,target):
        response=Response('https://api.groq.com/openai/v1/chat/completions',200,'search result',{},'2026-01-01T00:00:00Z','ok')
        return engine.add(target,engine.root,'seed',response,'search proposal',0)

    def link(self,engine,parent,target):
        response=Response(parent.url,200,'Published account link: '+target,{},'2026-01-01T00:00:00Z','ok')
        return engine.add(target,parent.url,'crosslink',response,'Published account link: '+target,parent.hop+1)

    def test_search_proposal_is_not_an_operator_supplied_depth_zero_seed(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,seed=self.make_engine(Path(directory))
            lead=self.search(engine,'https://codeberg.org/independent-alias')
            self.assertEqual(lead.hop,1)
            self.assertFalse(lead.provided_seed)
            self.assertEqual(seed.hop,0)

    def test_earlier_and_later_search_hits_do_not_flatten_a_published_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,seed=self.make_engine(Path(directory))
            destination=self.search(engine,'https://medium.com/@independent-alias')
            intermediate=self.link(engine,seed,'https://codeberg.org/independent-alias')
            self.search(engine,intermediate.url)
            self.link(engine,intermediate,destination.url)
            self.search(engine,destination.url)
            self.assertEqual((seed.hop,intermediate.hop,destination.hop),(0,1,2))
            self.assertIsNone(self.link(engine,destination,'https://dev.to/independent-alias'))

    def test_reciprocal_links_do_not_inflate_depth_or_move_the_seed(self):
        with tempfile.TemporaryDirectory() as directory:
            engine,seed=self.make_engine(Path(directory))
            engine.max_hops=3
            first=self.link(engine,seed,'https://codeberg.org/independent-alias')
            second=self.link(engine,first,'https://medium.com/@independent-alias')
            self.link(engine,first,seed.url)
            self.link(engine,second,first.url)
            self.assertEqual((seed.hop,first.hop,second.hop),(0,1,2))


if __name__=='__main__':unittest.main()
