"""Temporary parent scoring preserves inputs and the previous arithmetic."""
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from unincognito.engine import Engine
from unincognito.net import Response
from unincognito.store import Store


class ScoreCopyTests(unittest.TestCase):
    def test_branched_cyclic_graph_preserves_inputs_and_matches_deep_copies(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);store=Store(root/'db')
            store.confirm('s','Synthetic Person',{'occupation':'Student'},True,True,
                          seed_profiles=['https://github.com/synthetic'])
            engine=Engine(store,'s',root/'cache','offline')

            def link(url,parent,source,hop):
                response=Response(source,200,'Published link '+url,{},'2026-01-01T00:00:00Z','ok')
                node=engine.add(url,parent,'crosslink',response,'Published link '+url,hop,hard=True)
                node.state='ok';node.facts.append({'field':'nested','value':{'items':['unchanged']}})
                return node

            seed=link('https://github.com/synthetic',engine.root,'https://example.org/intake',0)
            seed.provided_seed=True
            first=link('https://codeberg.org/alias',seed.url,seed.url,1)
            second=link('https://dev.to/alias',first.url,first.url,2)
            last=link('https://medium.com/@alias',first.url,'https://example.org/about',2)
            link(last.url,second.url,second.url,3)
            link(first.url,last.url,last.url,3)

            def inputs():
                return [{k:v for k,v in asdict(n).items()
                         if k not in ('score','tier','explanation','calculation')}
                        for n in engine.nodes.values()]

            before=inputs()
            engine.recalculate()
            optimized=[(n.score,n.tier,n.explanation,deepcopy(n.calculation)) for n in engine.nodes.values()]
            self.assertEqual(inputs(),before)
            reference_engine=Engine(store,'s',root/'reference-cache','offline')
            reference_engine.nodes=deepcopy(engine.nodes)
            with patch('unincognito.engine.copy',deepcopy):
                reference_engine.recalculate()
            reference=[(n.score,n.tier,n.explanation,n.calculation) for n in reference_engine.nodes.values()]
            self.assertEqual(optimized,reference)
            self.assertEqual(inputs(),before)
            for attribute in ('namesake_status','operator_decision'):
                with self.subTest(exclusion=attribute):
                    setattr(first,attribute,'excluded')
                    engine.recalculate()
                    self.assertEqual((first.score,second.score,last.score),(0.0,0.0,0.0))
                    self.assertEqual(seed.score,1.0)
                    setattr(first,attribute,'')
            engine.recalculate()
            self.assertEqual(first.score,0.5)
            first.evidence[0].strength_tier='self_declaration_plus_fetch_confirmation'
            engine.recalculate()
            self.assertEqual(first.score,0.84)
            first.evidence[0].hard=False
            engine.recalculate()
            self.assertEqual(first.score,0.64)
            first.state='absent'
            engine.recalculate()
            self.assertEqual((first.score,second.score,last.score),(0.0,0.0,0.0))
            seed.provided_seed=False
            engine.recalculate()
            self.assertEqual(seed.score,0.5)


if __name__=='__main__':unittest.main()
