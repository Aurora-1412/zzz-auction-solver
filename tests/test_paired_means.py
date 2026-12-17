import time,unittest,itertools,math
import numpy as np
from auction.solver.trials import PRICE,compatible_trials
from auction.solver.space import ITEMS
from auction.solver.model import state_for
from auction.solver.live import BoardSearch,sample_board
from tests.test_means import A,B,item
from tests.checks import verify
from auction.solver import paired_means as means95
from auction.solver import means as mean94
from auction.ui import ladder

class PairedTests(unittest.TestCase):
    def test_joint_mass_against_enumeration(self):
        a,b=item('战术装备',32000),item('珠宝饰品',500)
        c=item('珠宝饰品',600)
        f=((A,32000,32000),(B,550,550),('全部/件数',5,5),('珠宝饰品/件数',2,2))
        other=item('工业物资',next(t['price'] for t in ITEMS if t['cat']=='工业物资'))
        slots=((a,b),(a,c,other),(a,b,c,other),(a,other),(other,b,c))
        plans=[(slots,tuple(range(5)),.65),(((a,),*slots[1:]),tuple(range(5)),.35)]
        w=np.ones(len(PRICE))
        w[a],w[b],w[c],w[other]=2.,4.,1.,3.
        exact=[]
        for gs,pos,p in plans:
            all_ids=np.array(list(itertools.product(*gs)))
            valid=all_ids[compatible_trials(all_ids.T,f,0)]
            exact.append(p*sum(math.prod(w[i]/sum(w[j] for j in g) for i,g in zip(row,gs)) for row in valid))
        job=BoardSearch(None,time.monotonic()+6.6)
        out=means95.sample(plans,w,f,0,mean94.branches(f,12),job,job.deadline,30000)
        self.assertEqual(len(out),2)
        for (v,p,r,ids,pos),expected in zip(out,exact):
            self.assertTrue(compatible_trials(ids.T,f,0).all())
            self.assertAlmostEqual(sum(p),expected,delta=.004)

    def test_grid_price_and_conflict(self):
        a,b=item('战术装备',386000),item('珠宝饰品',500)
        f=(('战术装备/每格均价',193000,193000),(B,500,500))
        job=BoardSearch(None,time.monotonic()+6.6)
        def draw(gs,end):
            return means95.sample([(gs,tuple(range(len(gs))),1)],np.ones(len(PRICE)),f,0,mean94.branches(f,12),job,end,100)
        self.assertEqual(draw(((a,b),),job.deadline),[])
        self.assertIsNone(draw(((a,),(b,)),0))
        self.assertTrue(np.all(draw(((a,),(b,)),job.deadline)[0][0]==386500))

    def test_suppressed(self):
        line=ladder.sample_span(([100,200,300],[0,1,1],None),'布局穷举·物品抽样')
        self.assertIn('200～300',line)
        self.assertIn('非上下限',line)
        self.assertFalse(ladder.sample_span(None,'旧样本复核 · 待重算'))
