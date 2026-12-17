import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import numpy as np
from auction.solver import live
from auction.history.replay import Display,write_replay,load_replay
from auction.solver.model import state_for
from tests.test_board import work,ones
from tests.checks import verify

class Adaptive(unittest.TestCase):
 def test_concentration_only(self):
    from auction.ui import ladder
    from auction.app import ranked_bands
    from auction.solver.model import PriceDistribution
    self.assertAlmostEqual(live.ess_of(np.ones(100)),100)
    self.assertAlmostEqual(live.ess_of([99]+[1]*99),3.96)
    self.assertEqual(ladder.ess_text(31.5),'当前 ESS 31.5')
    d=PriceDistribution(200,((0,100,1.),(100,300,99.)),effective_samples=1,
                        reliability_source='本盘组合推演',ess=1,layout_ess=1)
    self.assertFalse(ladder.suppress(d,1))
    self.assertEqual([p for _,p in ranked_bands(d)],['99%','1%'])
 def test_one_layout_displays_and_replays(self):
    from auction.ui import ladder
    for source in ('本盘组合推演','布局穷举·价格卷积','布局穷举·物品抽样'):
        job=work()
        job.publish(np.array([100,200]),np.array([99.,1.]),source,1,
                    np.array([0,0]),[(np.array([[ones[0]],[ones[1]]]),(0,))])
        d=job.result.distribution
        self.assertLess(d.ess,2)
        self.assertEqual(d.layout_ess,1)
        self.assertFalse(ladder.suppress(d,1))
        self.assertTrue(d.steps)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'review.json'
            write_replay(path,[Display('最终拍卖',steps=d.steps,ess=d.ess,reliability_source=source)])
            replay=load_replay(path)[0]
            self.assertEqual(replay.steps,d.steps)
            self.assertAlmostEqual(replay.ess,d.ess)

 def test_duplicate(self):
    a,b=ones[:2]
    trace=[(np.array([[a,b],[b,a]]),(0,1)),(np.array([[b,a]]),(1,0)),(np.array([[a,b]]),(1,3))]
    masses=live.layout_weights(trace,np.array([1.,1.,1.,1.]))
    self.assertEqual(len(masses),2)
    self.assertAlmostEqual(live.ess_of(list(masses.values())),1.6)
 def test_weights(self):
    self.assertAlmostEqual(live.ess_of([1e-230,2e-230]),1.8)
    self.assertEqual(live.ess_of([0.,0.]),0.)
 def test_cap_and_prior(self):
    s=state_for([],[dict(x=1,y=1,w=1,h=1)],10,entry=50000,turn=2)
    j=work()
    with patch.object(live,'MAX_DRAWS',535),patch.object(live,'partial_trials',wraps=live.partial_trials) as fn:
        live.sample_board(s,j,j.deadline)
    self.assertEqual(j.result.draws,535)
    self.assertGreater(len(fn.call_args_list),1)
    for call in fn.call_args_list:np.testing.assert_array_equal(call.args[5],j.info['catalog'])
    verify(j.result,j.info)
 def test_replay(self):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'test.json'
        write_replay(p,[Display('最终拍卖',ess=3500.,layout_ess=101.2)])
        self.assertEqual(load_replay(p)[0].layout_ess,101.2)
if __name__=='__main__':unittest.main()
