from itertools import product
import unittest
import numpy as np
from auction.solver.fixed_grade import sampler,fixed_pair
from auction.solver.trials import partial_trials,PRICE,GRADE,AREA,compatible_trials
class Tests(unittest.TestCase):
 def setUp(self):
    self.q=np.array([1,1,1,1,2,0])
    self.a=np.array([1,1,1,2,1,1])
    self.v=np.array([100,100,150,250,300,200])
    self.w=np.array([1.,2.,2.,4.,3.,1.])
    self.slots=[(4,1,2,0),(1,0,2,5),(3,4)]
 def test_mass(self):
    expected=0.
    for ids in product(*self.slots):
        ix=np.array(ids)
        b=ix[self.q[ix]==1]
        if self.a[b].sum()==2 and self.v[b].sum()==250:
            expected+=np.prod([self.w[i]/self.w[list(g)].sum() for i,g in zip(ids,self.slots)])
    draw=sampler((1,2,250),self.q,self.a,self.v,self.w,None)
    for slots in (self.slots,self.slots[::-1]):
        p,m=draw(slots,np.random.default_rng(1),5000)
        np.testing.assert_allclose(m,expected)
        for row,group in zip(p,slots):self.assertTrue(np.isin(row,group).all())
        self.assertTrue(((self.v[p]*(self.q[p]==1)).sum(0)==250).all())
        self.assertTrue(((self.a[p]*(self.q[p]==1)).sum(0)==2).all())
        self.assertAlmostEqual((p==1).sum()/((p==1)|(p==0)).sum(),2/3,delta=.05)
 def test_zero(self):
    draw=sampler((1,0,0),self.q,self.a,self.v,self.w,None)
    p,m=draw(self.slots,np.random.default_rng(2),5)
    self.assertFalse((self.q[p]==1).any())
    self.assertIsNone(draw([(0,1,2)],np.random.default_rng(0),5))
 def test_infeasible(self):
    draw=sampler((1,2,201),self.q,self.a,self.v,self.w,None)
    self.assertIsNone(draw(self.slots,np.random.default_rng(0),5))
 def test_scopes(self):
    self.assertIsNone(fixed_pair([('B/占格',2,3),('B/总价',200,200)],'CBASZ'))
    self.assertEqual(fixed_pair([('S/占格',2,2),('S/总价',200,200)],'CBASZ'),(3,2,200))
 def test_overlap(self):
    from auction.solver.space import ITEMS
    g=tuple(i for i,it in enumerate(ITEMS) if AREA[i]==1 and it['q']=='B' and PRICE[i]==1550)
    h=tuple(i for i,it in enumerate(ITEMS) if AREA[i]==1 and it['q']=='C')
    facts=(('B/占格',1,1),('B/总价',1550,1550),('工业物资/件数',1,1))
    out=[]
    totals,_,_,_=partial_trials(((1,1,1,1),(2,1,1,1)),(g,h),(),facts,np.array([[2]]),np.ones(len(PRICE)),(),conditional=True,board_only=True,adjust_red=True,trace=out)
    ids=out[0][0]
    self.assertTrue(compatible_trials(ids.T,facts,2).all())
    np.testing.assert_array_equal(PRICE[ids].sum(1),totals)
if __name__=='__main__':unittest.main()
