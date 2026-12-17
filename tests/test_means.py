import unittest,tempfile,time,itertools,math
from pathlib import Path
from unittest.mock import patch
import numpy as np
from auction.solver.live import LiveForecast
from auction.solver.model import state_for
from auction.solver.trials import PRICE,AREA,compatible_trials
from auction.solver.space import ITEMS
from auction.solver import means as m
from auction.history import quota as quota94
from auction.history import clue_log
from auction.history import screenshots as shot_history
from auction.recognition import vision

A='战术装备/单件均价'
B='珠宝饰品/单件均价'
facts=((A,156437.5,156437.5),(B,29531.25,29531.25))

def item(cat,price):
    return next(i for i,a in enumerate(ITEMS) if a['cat']==cat and a['price']==price)

class MeanTests(unittest.TestCase):
    def test_price_grid(self):
        self.assertEqual(math.gcd(*map(int,PRICE)),50)
        opts=m.branches(facts,120)
        self.assertEqual([n for n,_ in opts[A]],list(range(4,121,4)))
        self.assertEqual([n for n,_ in opts[B]],list(range(8,121,8)))
        self.assertEqual(m.branches(((A,16.67,16.67),),4)[A],((3,50),))
        self.assertIn('625,750',m.describe(opts)[0])

    def test_dp_prunes(self):
        opts=m.branches(facts[:1],8)
        groups=[(item('战术装备',v),) for v in (386000,32000,17750,190000)]
        narrowed=m.narrow_domains(opts,groups,(),12,None)
        self.assertEqual(narrowed[A],((4,625750),))
        self.assertIn(('战术装备/总价',625750,625750),m.resolved((),narrowed))
        groups[1]=(item('战术装备',156000),)
        self.assertFalse(m.narrow_domains(opts,groups,(),12,None)[A])

    def test_grid_units(self):
        key='战术装备/每格均价'
        i=item('战术装备',386000)
        opts=m.narrow_domains(m.branches(((key,193000.,193000.),),2),[(i,)],(),2,None)
        self.assertIn(('战术装备/占格',2,2),m.resolved((),opts))

    def test_overlap_falls_back(self):
        self.assertIsNone(m.make_sampler((facts[0],('全部/单件均价',100,100)),np.ones(len(ITEMS)),24,0))

    def test_weight_against_exhaustive(self):
        # One ambiguous slot can only be A or B, others also allow neither.
        a,b=item('战术装备',32000),item('珠宝饰品',500)
        c=next(i for i,t in enumerate(ITEMS) if t['cat']=='工业物资' and AREA[i]==1)
        slots=((a,b),(a,b,c),(a,c),(b,c),(a,b,c))
        w=np.ones(len(ITEMS))
        w[a],w[b],w[c]=2.,3.,5.
        f=((A,32000,32000),(B,500,500))
        prob=0.;first=0.
        for ids in itertools.product(*slots):
            if a not in ids or b not in ids:continue
            p=math.prod(w[i]/sum(w[j] for j in g) for i,g in zip(ids,slots))
            prob+=p;first+=p*(ids[0]==a)
        rng=np.random.default_rng(9381)
        sampler=m.make_sampler(f,w,12,0)
        total=hits=0
        for _ in range(128):
            picks,mass=sampler.draw(slots,rng,32,draws=512,take=256)
            self.assertTrue(compatible_trials(picks,f,0).all())
            total+=mass.sum()/32
            hits+=mass[picks[0]==a].sum()/32
        self.assertAlmostEqual(total/128,prob,delta=.014)
        self.assertAlmostEqual(hits/total,first/prob,delta=.025)

    def test_single_forced_pair(self):
        a,b=item('战术装备',32000),item('珠宝饰品',500)
        f=((A,32000,32000),(B,500,500))
        sampler=m.make_sampler(f,np.ones(len(ITEMS)),12,2)
        picks,weight=sampler.draw(((a,),(b,)),np.random.default_rng(5),16)
        self.assertTrue(np.all(picks[0]==a) and np.all(picks[1]==b))
        self.assertAlmostEqual(weight.sum()/16,1.)
        self.assertIsNone(sampler.draw(((a,b),),np.random.default_rng(2),16))

    def test_deadline(self):
        live=LiveForecast()
        try:
            start=time.monotonic()
            job=live.request(state_for([],[],10),None,start)
            self.assertAlmostEqual(job.deadline-start,10.)
            self.assertIs(live.request(state_for([],[],10),None,start+2),job)
            self.assertAlmostEqual(job.deadline-start,10.)
        finally:live.close()

    def test_size_support(self):
        domains=m.branches((('2格/单件均价',1007.14,1007.14),),120)
        self.assertEqual(m.size_counts(domains,120),{2:set(range(7,61,7))})
        domains['2格/每格均价']=((14,7050),(15,7050),(22,7050))
        self.assertEqual(m.size_counts(domains,120),{2:{7}})
        self.assertEqual(m.size_counts({'A/单件均价':((1,500),)},120),{})

    def test_install_budget(self):
        for size in (0,120_000_000,620_000_000,930_000_000):
            trace,logs,total=quota94.limits(size)
            self.assertTrue(0<=trace<=logs<=total<=800_000_000)
            self.assertLess(size+total,1_000_000_000)

    def test_quota(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            path=root/'existing.data'
            path.write_bytes(b'untouched')
            with self.assertRaises(OSError):quota94.reserve(root,100,4000)
            self.assertEqual(path.read_bytes(),b'untouched')

    def test_rim(self):
        image=np.zeros((800,1280,3),np.uint8)
        x,y=round(vision.X0),round(vision.Y0)
        image[y:y+5,x:x+42]=240
        image[y:y+42,x:x+5]=240
        self.assertFalse(vision.dashed_marker(image,0,0))
        for pos in (10,20,30):
            image[y:y+5,x+pos:x+pos+4]=20
            image[y+pos:y+pos+4,x:x+5]=20
        self.assertTrue(vision.dashed_marker(image,0,0))
        state=state_for([], [dict(x=2,y=3,w=0,h=0,confirmed_dashed=True,q='A')],10)
        self.assertEqual(state.space.anchors,((2,3,0,0),))
