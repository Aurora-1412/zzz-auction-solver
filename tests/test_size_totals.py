import itertools
import math
import unittest
from types import SimpleNamespace

import numpy as np

from auction.solver import endgame, trials
from auction.solver.size_totals import SizeTotals, size_targets
from auction.solver.trials import AREA, GRADE, PRICE, ITEMS


def item(grade, price, area):
    return int(np.flatnonzero((GRADE == grade) & (PRICE == price) & (AREA == area))[0])


class SizeTotalsTests(unittest.TestCase):
    def setUp(self):
        self.w = np.ones(len(ITEMS))
        self.rng = np.random.default_rng(265)
        self.pair = (item(3, 200000, 2), item(4, 200000, 2))
        self.w[self.pair[0]] = 4.

    def test_strata_preserve_prior_including_overflow(self):
        dp = SizeTotals({2: {4: 800000}}, self.w, lambda: None)
        ids, mass = dp.draw([self.pair]*4, self.rng, 4096)
        reds = (GRADE[ids] == 4).sum(0)
        got = np.bincount(np.minimum(reds,3), weights=mass) / len(mass)
        np.testing.assert_allclose(got, [.4096, .4096, .1536, .0272])
        self.assertAlmostEqual(mass[reds == 4].sum()/len(mass), .0016, delta=.001)
        self.assertTrue((PRICE[ids].sum(0) == 800000).all())

    def test_two_means_against_brute_force(self):
        targets = size_targets({'2格/每格均价': ((4, 400000),),
                                '1格/单件均价': ((2, 120000),)})
        single = (item(3, 60000, 1), item(3, 120000, 1))
        cheap = int(np.flatnonzero((AREA==2) & (PRICE%1000!=0))[0])
        slots = [single, self.pair+(cheap,), single, self.pair]
        dp = SizeTotals(targets, self.w, lambda: None)
        ids, mass = dp.draw(slots, self.rng, 128)
        self.assertTrue((PRICE[ids[[0,2]]].sum(0)==120000).all())
        self.assertTrue((PRICE[ids[[1,3]]].sum(0)==400000).all())
        expected = np.zeros(3)
        for row in itertools.product(*slots):
            if PRICE[row[0]]+PRICE[row[2]]!=120000 or PRICE[row[1]]+PRICE[row[3]]!=400000:
                continue
            expected[sum(GRADE[i]==4 for i in row)] += math.prod(
                self.w[i]/self.w[list(g)].sum() for i,g in zip(row,slots))
        np.testing.assert_allclose(np.bincount((GRADE[ids]==4).sum(0), weights=mass)/128, expected)
        # A red outside the required highest-grade size cannot be the only red.
        dp.peak_size = 1
        ids, mass = dp.draw(slots, self.rng, 128)
        self.assertTrue((GRADE[ids] < 4).all())
        self.assertAlmostEqual(mass.mean(),expected[0])

    def test_failure_modes(self):
        dp = SizeTotals({2: {1: 130000}}, self.w, lambda: None)
        self.assertIsNone(dp.draw([self.pair], self.rng, 32))
        dp.targets[2][1] = 200000
        dp.budget = 0
        self.assertIs(dp.draw([self.pair], self.rng, 32), NotImplemented)

    def test_exhausted_grade_likelihood(self):
        single = item(3,60000,1)
        blocked = int(np.flatnonzero((AREA==1) & (GRADE==0))[0])
        wide = next(i for i,t in enumerate(ITEMS) if t['w']==2 and t['h']==1 and t['q']=='A')
        prior = trials.fitting_mass((single,blocked,wide), self.w)
        self.assertEqual(prior(3),3.)
        self.assertEqual(prior(2),2.)
        pool = (single,wide)
        ctrl = SimpleNamespace(prior_mass=prior,check=lambda:None)
        plans = endgame.enumerate_space((),(),pool,1,(2,2),(),self.w,(),ctrl)
        self.assertAlmostEqual(sum(m for s,p,m in plans if len(s)==1),1/3)
        self.assertAlmostEqual(sum(m for s,p,m in plans if len(s)==2),1/6)
        ctrl.tilt = trials.proposal_scale(pool,self.w,3.)
        _, _, mass = trials.partial_trials((),(),pool,(),np.full((512,1),2),self.w,(),
                                          board_only=True,conditional=True,control=ctrl)
        self.assertAlmostEqual(mass.sum()/512,1/2,delta=.02)
