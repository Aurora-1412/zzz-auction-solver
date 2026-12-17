import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np

from auction.solver.rooms import red_count_weight
from auction.app import confirmed_red,shop_rows
from auction.solver.model import TEXT
from auction.clues.rules import rule
from auction.clues import recommendations as dc

class DynamicTests(unittest.TestCase):
    def setUp(self):
        self.items=[dict(q=q,w=1,h=1,cat='收藏纪念',price=v) for q,v in zip('CZ',[100,1000])]
        ids=np.tile(np.arange(2),32).reshape(-1,1)
        self.batch=dc.Batch(np.tile([100,1000],32),np.full(64,1/64),
                            ids,np.repeat(np.arange(32),2),0,self.items)

    def test_no_extra_red(self):
        np.testing.assert_array_equal(red_count_weight(np.arange(5)),np.ones(5))
        self.assertEqual(red_count_weight(3),1)
        self.assertFalse(confirmed_red([]))
        self.assertFalse(confirmed_red([dict(scope='Z',kind='件数',value='0')]))
        self.assertTrue(confirmed_red([dict(scope='Z',kind='总价',value='300')]))
        self.assertTrue(confirmed_red([dict(scope='全部',kind='最高品质',value=4)]))

    def test_interval(self):
        calc=dc.Evaluate(self.batch)
        for cid in (8001,8206,8305,2301,2101,16001):
            drop,improvement,coverage=calc.score(rule(TEXT[cid]),np.ones(2))
            self.assertAlmostEqual(drop,900)
            self.assertGreater(improvement,0)
            self.assertAlmostEqual(coverage,1)
        for cid in (8201,2201,2401):
            drop,improvement,_=calc.score(rule(TEXT[cid]),np.ones(2))
            self.assertAlmostEqual(drop,0)
            self.assertAlmostEqual(improvement,0)

    def test_weighted(self):
        b=self.batch
        b.w=np.tile([.99,.01],32)/32
        self.assertEqual(dc.Evaluate(b).width,0)
        np.testing.assert_equal(dc.bands(np.array([5,7,90]),np.array([.5,.5,1e-20]),np.array([0,0,1]),2),[[5,7],[90,90]])

    def test_dont_recommend_weak_or_acquired(self):
        rows=[dict(eligible=True,cid=i,slot=i,cost=3000) for i in (1,2)]
        rows.append(dict(eligible=False,cid=3,slot=3,rank='已购',cost=3000))
        data={1:(10000,5000,-100,.72),2:(10000,2000,200,.90)}
        ranked=dc.order_rows(rows,data)
        self.assertEqual([q['rank'] for q in ranked],['首选','不稳','已购'])
        self.assertEqual(ranked[0]['cid'],2)
        self.assertIn('20.0%',dc.reduction(ranked[0]))
        for pending in [None,{}]:
            self.assertFalse(any(q['eligible'] for q in dc.order_rows(rows,pending)))
        self.assertNotIn('rank',rows[0])

    def test_async_cache_reset(self):
        s=dc.LiveRanking();self.addCleanup(s.close)
        r=SimpleNamespace(trace=(object(),),layouts=48,draws=2048,finished=True,
            distribution=SimpleNamespace(ess=1,layout_ess=1,reliability_source='本盘组合推演'))
        with patch.object(dc,'evaluate',side_effect=[{1:3},{2:5},{2:7}]) as mock:
            self.assertEqual(s.get(r,3,[1],(1,),False),{1:3})
            self.assertEqual(s.get(r,3,[1],(1,),True),{1:3})
            self.assertEqual(s.get(r,3,[1],(2,),False),{2:5})
            r.trace=(object(),)
            self.assertEqual(s.get(r,3,[1],(2,),False),{2:7})
            r.layouts=8
            self.assertEqual(s.get(r,3,[1],(2,),False),{})
            self.assertEqual(mock.call_count,3)
            self.assertIsNone(s.trace)

if __name__=='__main__':unittest.main()
