import unittest
import numpy as np
from auction.ui import ladder
from auction.solver.trials import matched_picks,ITEMS,PRICE
from auction.solver.marginal import conditional_table,conditional_values

class DecisionTests(unittest.TestCase):
    def test_price_and_ties(self):
        curve=ladder.curve([480000,1050000],[1,1])
        self.assertEqual(ladder.risk_stats(curve,700000),(.5,65000,220000))
        self.assertEqual(ladder.risk_stats(curve,480000),(0.,285000,0))
        self.assertEqual(ladder.risk_stats(curve,1200000),(1.,-435000,435000))
        self.assertEqual(ladder.cap(curve,.7,0),480000)
        self.assertEqual(ladder.cap(curve,.5,0),1050000)

    def test_wallet_and_grid(self):
        curve=ladder.curve([480000,1050000],[1,1])
        self.assertEqual(ladder.cap(curve,.5,100000,50000,100000,630000),550000)
        self.assertIsNone(ladder.cap(curve,.7,440000,50000,100000))
        self.assertIn('70% 无',ladder.bids(curve,50000,dict(highest=250000,step=250000),50000,700000))
        self.assertIn('等待',ladder.bids(curve,50000,dict(),None,700000))

    def test_marginal(self):
        ids=tuple(i for i,t in enumerate(ITEMS) if t['cat']=='收藏纪念' and t['w']==4 and t['h']==3 and t['price'] in (480000,1050000))
        self.assertEqual(len(ids),2)
        w=np.ones(len(ITEMS))
        w[PRICE==480000]=3
        tab=conditional_table((ids,),ids,(('S/件数',2,2),),w)
        means=conditional_values(tab,np.array([ids,ids[::-1]]))
        np.testing.assert_allclose(means,[[1245000]*2,[1530000]*2])
        for kind in ('总价','单件均价','每格均价','最高品质单价','占格最多单价'):
            tab=conditional_table((),ids,(('全部/'+kind,480000,480000),),w)
            np.testing.assert_allclose(conditional_values(tab,np.array([ids]).T),[PRICE[list(ids)]]*2)

    def test_joint_clue(self):
        group=(0,1,2,3)
        cdfs={group:(np.arange(4),np.array([.1,.4,.7,1.]))}
        f=np.array([[0,0,1,1]])
        ids,m=matched_picks([group]*2,cdfs,f,np.array([1]),np.random.default_rng(42),1024,8000)
        np.testing.assert_equal(f[0,ids].sum(axis=0),np.ones(len(m)))
        self.assertAlmostEqual(float(m.mean()),.48,delta=.04)
        self.assertAlmostEqual(float((ids==0).sum()/len(m)),.25,delta=.03)
        self.assertAlmostEqual(float((ids==2).sum()/len(m)),.5,delta=.03)

    def test_empty_denominator(self):
        group=(0,1)
        cdfs={group:(np.arange(2),np.array([.5,1.]))}
        def pick(present,target=0):
            return matched_picks([group],cdfs,np.zeros((1,2),int),np.array([target]),np.random.default_rng(1),1024,50,np.array(present))
        self.assertIsNone(pick([False,False]))
        self.assertIsNone(pick([True,True],1))
        self.assertTrue((pick([True,False])[0]==0).all())
        self.assertEqual((pick([True,True])[0]==1).sum(),25)
