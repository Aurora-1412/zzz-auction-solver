import unittest,itertools,time
from unittest.mock import patch
import numpy as np
from auction.solver import inference as engine
from auction.ui import ladder
from auction.solver import endgame
from auction.solver import particles as particles8
from auction.solver.trials import AREA,PRICE,GRADE,compatible_trials,rectangle
from auction.solver.live import BoardSearch,sample_board
from auction.solver.model import state_for, catalog_weights, bounds
from auction.solver.groups import BoardInfeasible
from auction.recognition.vision import parse_stat
from tests.checks import verify

def job():
    return BoardSearch(None,time.monotonic()+10)

class InferenceTests(unittest.TestCase):
    def test_support(self):
        sizes=(1,2,4,6,9)
        for n in range(1,5):
            for target in range(1,25):
                brute={x for seq in itertools.combinations_with_replacement(sizes,n) if sum(seq)==target for x in seq}
                self.assertEqual(engine.support(sizes,n,target),brute)
        self.assertEqual(engine.support(sizes,13,19),{1,2,4,6})
    def test_forced_area(self):
        pick=lambda area:int(np.flatnonzero((GRADE==2)&(AREA==area))[0])
        facts=(('A/件数',13,13),('A/占格',19,19))
        allowed=np.ones(len(AREA),bool)
        pools,hidden=engine.prune(facts,[(pick(6),)],allowed)
        self.assertEqual(set(AREA[hidden&(GRADE==2)]),{1,2})
        with self.assertRaises(BoardInfeasible):engine.prune(facts,[(pick(i),) for i in (6,2,2)],allowed)
    def test_price_support(self):
        ids=np.flatnonzero(GRADE==2)
        a,b=map(int,PRICE[ids[:2]])
        _,hidden=engine.prune((('A/件数',2,2),('A/总价',a+b,a+b)),[(int(ids[0]),)],np.ones(len(AREA),bool))
        self.assertEqual(set(PRICE[hidden&(GRADE==2)]),{b})
    def test_masks(self):
        mask=rectangle(10,0,2,2)|rectangle(0,1,3,2)|rectangle(7,4,1,1)
        self.assertEqual(len(engine.components(mask)),3)
        self.assertEqual(engine.min_pieces(mask,((1,1),(2,2),(3,2))),3)
        self.assertGreater(engine.min_pieces(mask,((2,2),(3,2))),120)
    def test_largest(self):
        f=parse_stat('随机1件占格最多藏品的占格数为６格。')
        self.assertEqual(f['kind'],'占格最多单件占格')
        facts=state_for([f],[],10).facts
        self.assertIsNotNone(bounds((),facts,10))
        i,j,k=[np.flatnonzero(AREA==a)[0] for a in (2,6,9)]
        self.assertEqual(compatible_trials(np.array([[i,i,j],[i,j,k]]),facts,0).tolist(),[False,True,False])
        self.assertEqual(parse_stat('占格恰好为4格的藏品的数量为3件。')['scope'],'4格')
        self.assertIsNone(parse_stat('所有B级藏品的总数量为?件。'))
        self.assertEqual(ladder.parse('全部 最高品质 S',('全部',))[0][-1],'3')
    def test_convolution(self):
        ids=tuple(int(np.flatnonzero((AREA==1) & (GRADE==g))[0]) for g in range(5))
        plans=[((ids,)*4,tuple(range(4)),1.)]
        weights=catalog_weights(50000)
        for facts in [(),(('C/件数',1,2),)]:
            def aggregate(fn):
                result={}
                for v,m,z,rows,pos in fn(plans,weights,facts,0,job()):
                    self.assertTrue(compatible_trials(rows.T,facts,0).all())
                    np.testing.assert_array_equal(v,PRICE[rows].sum(1))
                    for x,p,n in zip(v,m,z):result[x,n]=result.get((x,n),0)+p
                return result
            a,b=aggregate(endgame.identities),aggregate(engine.convolve)
            self.assertTrue(a)
            self.assertEqual(a.keys(),b.keys())
            for k in a:self.assertAlmostEqual(a[k],b[k],places=12)
    def test_audit(self):
        a=dict(scope='A',kind='件数',value='7')
        s=state_for([a],[],10)
        lines,missing,pending=ladder.audit(s,[a],(),dict(stats=[dict(a,value=8)]))
        self.assertFalse(missing)
        self.assertEqual(pending,['A8件'])
        self.assertEqual(ladder.audit(s,[dict(a,value=9)],(),{})[1],['A9件'])
    # Keep repeated trace verification within the job deadline on slower Macs.
    @patch("auction.solver.live.MAX_DRAWS", 4096)
    def test_filter(self):
        s=state_for([], [dict(x=1,y=1,w=1,h=1,q='C')],10,entry=50000,turn=2)
        j=job();sample_board(s,j,j.deadline)
        s2=state_for([dict(scope='Z',kind='件数',value=0)],[dict(x=1,y=1,w=1,h=1,q='C')],10,entry=50000,turn=2)
        def run_filter(timeout):
            k=job()
            k.previous=(s,j.result)
            seen=[]
            pub=k.publish
            def record(*args):
                pub(*args)
                seen.append(args[2])
                verify(k.result,k.info)
                self.assertFalse(k.result.reds.any())
            k.publish=record
            # Advance only the optional reuse clock. The overall job still
            # runs with its normal deadline on both fast and slow hosts.
            with patch.object(particles8, 'monotonic', return_value=k.created) as clock:
                if timeout:
                    clock.side_effect=[k.created,k.created+1]
                sample_board(s2,k,k.deadline)
            return seen

        seen=run_filter(timeout=False)
        self.assertEqual(seen[0],'旧样本复核 · 待重算')
        self.assertEqual(seen[-1],'本盘组合推演')
        seen=run_filter(timeout=True)
        self.assertEqual(set(seen),{'本盘组合推演'})
