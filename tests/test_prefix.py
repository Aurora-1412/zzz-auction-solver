import time,unittest
from types import SimpleNamespace
import numpy as np
from auction.solver.live import BoardSearch,sample_board
from auction.solver.space import covered_layouts,row_mask
from auction.solver.groups import BoardInfeasible,grouped_price_draws
from auction.solver.trials import board_profiles,joint_averages,AREA
from auction.solver.model import state_for,occupied_cell_options,packing_footprint,board_hit_estimate,catalog_weights,valuation
from tests.checks import verify
from auction.solver import endgame
from auction.ui import ladder

class PrefixTests(unittest.TestCase):
    def test_all_sizes(self):
        rng=np.random.default_rng(23)
        for n in range(1,121):
            p=board_profiles((0,)*10,(n,n),1,rng)[0]
            mask=(1<<n)-1
            self.assertEqual(row_mask(p),mask)
            self.assertEqual(list(endgame.boards(0,10,(n,n))),[(mask,1.)])

    def test_final_98(self):
        # The ninth row is only two cells wide.
        state=state_for([], [dict(x=2,y=9,dashed=True,q='S')],10,turn=4)
        self.assertEqual(occupied_cell_options(state)[0],98)
        self.assertEqual(packing_footprint(state)[0],(12,)*8+(2,0))
        self.assertEqual(list(endgame.boards(1<<97,10,(97,98))),[((1<<98)-1,1.)])
        rng=np.random.default_rng(5)
        self.assertFalse(len(board_profiles((0,)*8+(2,0),(97,97),4,rng)))
        self.assertFalse(len(board_profiles((0,0),(3,4),4,rng,(2,12))))

    def test_hidden_cells_allowed_to_left(self):
        # A gap in observations must be filled by the simulator.
        s=state_for([dict(scope='全部',kind='占格',value='27')],[dict(x=3,y=3,w=1,h=1)],3,turn=3)
        job=BoardSearch(None,time.monotonic()+3)
        sample_board(s,job,job.deadline)
        self.assertGreater(job.result.draws,0)
        verify(job.result,job.info)
        for ids,pos in job.result.trace:
            self.assertTrue(np.all(AREA[ids].sum(1)==27))

    def test_fixed_and_solver(self):
        self.assertFalse(covered_layouts(((2,1,1,1),),(((1,1),),),1))
        self.assertFalse(covered_layouts(((1,2,1,1),),(((1,1),),),2))
        self.assertTrue(covered_layouts(((1,1,1,1),),(((1,1),),),1))
        ones=tuple(map(int,np.flatnonzero(AREA==1)))
        with self.assertRaises(BoardInfeasible):
            grouped_price_draws(((12,1,1,1),),(ones,),ones,1,(('全部/占格',1,1),),catalog_weights(0),1,time.monotonic()+5,np.random.default_rng(5))

    def test_reference_high_badcase(self):
        # The independent item maxima need not fit together.
        ref=(790600,5166500)
        hit=board_hit_estimate((790600,7000000),ref,mean=6000000)
        self.assertEqual(hit,board_hit_estimate((790600,7000000),(790600,900000),mean=6000000))
        self.assertEqual(hit[1][1],7000000)
        self.assertIsNone(board_hit_estimate((0,None),ref))
        self.assertIsNone(valuation(state_for([],[],10,ref,turn=2))[1])

    def test_suppression(self):
        d=SimpleNamespace(ess=11.2,layout_ess=10.71,reliability_source='本盘组合推演')
        self.assertFalse(ladder.suppression_reason(d))
        d.ess=50;d.layout_ess=3.9
        self.assertFalse(ladder.suppression_reason(d))
        d.layout_ess=4
        self.assertFalse(ladder.suppress(d,4))
        a=('战术装备/单件均价',156437.5,156437.5)
        b=('珠宝饰品/单件均价',29531.25,29531.25)
        self.assertTrue(joint_averages((a,b)))
        self.assertFalse(joint_averages((a,a)))
