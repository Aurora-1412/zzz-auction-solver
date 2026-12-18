import time
import unittest
from random import Random

import numpy as np

from auction.solver import live, model, trials


class FixedTotalTests(unittest.TestCase):
    def test_count_mixture_against_exact_paths(self):
        # For three cells and two items the paths (1,2) and (2,1) have
        # different mass: a single is forced at the right edge in (2,1).
        draw = trials.fixed_count_draws([(1,1,(1,),1.), (2,1,(2,),3.)])
        rng = Random(156)
        mass = np.zeros(2)
        adjusted = np.zeros(2)
        def prior(mask):
            return 2. if mask.bit_count()==1 else 5.
        for _ in range(20000):
            for totals, correction in ((mass,None), (adjusted,prior)):
                slots, positions = [], []
                w = draw(7,2,rng,slots,positions,correction)
                if w:
                    self.assertEqual(sum(g[0] for g in slots),3)
                    self.assertEqual(positions,[0,slots[0][0]])
                    totals[slots[0][0]-1] += w/20000
        np.testing.assert_allclose(mass,[1/4*3/4,3/4],atol=.012)
        np.testing.assert_allclose(adjusted,[1/5*3/5,3/5*1/2],atol=.012)

    def test_row_wrap_and_occupied_cells(self):
        draw = trials.fixed_count_draws([(2,1,(1,),1.)])
        rng = Random(2)
        self.assertEqual(draw(3<<11,1,rng,[],[]),0.)
        self.assertEqual(draw(5,1,rng,[],[]),0.)
        self.assertEqual(draw(3,3,rng,[],[]),0.)
        self.assertAlmostEqual(draw(3<<10,1,rng,[],[]),1.)
        self.assertEqual(draw(0,0,rng,[],[]),1.)

    def test_large_fixed_count_with_and_without_red(self):
        from unittest.mock import patch
        for red in (None,1):
            stats = [dict(scope='全部',kind='件数',value='46')]
            marks = []
            if red:
                stats.append(dict(scope='Z',kind='件数',value=str(red)))
                marks.append(dict(x=7,y=4,w=1,h=2,q='Z',cat=''))
            state = model.state_for(stats,marks,10,(13800,),50000,turn=1)
            job = live.BoardSearch(None,time.monotonic()+8)
            with patch.object(live,'MAX_DRAWS',4096):
                live.sample_board(state,job,job.deadline)
            r = job.result
            self.assertEqual(r.distribution.reliability_source,'本盘组合推演')
            self.assertGreater(r.distribution.layout_ess,5)
            self.assertTrue(np.isclose(r.samples[1].sum(),1.))
            if red:
                self.assertTrue((r.reds==1).all())
            for ids,positions in r.trace:
                self.assertEqual(ids.shape[1],46)
                self.assertTrue(trials.compatible_trials(ids.T,job.info['facts'],len(marks)).all())
                occupied = 0
                for index,pos in zip(ids[0],positions):
                    item = trials.ITEMS[index]
                    y,x = divmod(pos,12)
                    self.assertLessEqual(x+item['w'],12)
                    self.assertLessEqual(y+item['h'],10)
                    mask = trials.rectangle(x,y,item['w'],item['h'])
                    self.assertFalse(mask & occupied)
                    occupied |= mask
                self.assertEqual(occupied,(1<<occupied.bit_count())-1)
