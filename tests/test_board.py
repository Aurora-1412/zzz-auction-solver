import unittest,time,tempfile
from pathlib import Path
import numpy as np
from auction.solver.live import BoardSearch,sample_board
from auction.solver.model import state_for,catalog_weights,occupied_minimum
from auction.solver.space import ITEMS
from auction.solver.trials import GRADE,PRICE,rectangle
from auction.solver.groups import grouped_price_draws
from auction.history.replay import Display,write_replay,load_replay
from tests.checks import verify
from auction.solver import endgame
from auction.history import archive as audit3
from unittest.mock import patch

ones=tuple(i for i,a in enumerate(ITEMS) if a['w']==a['h']==1)
two=next(i for i,a in enumerate(ITEMS) if a['w']==2 and a['h']==1)
def work():return BoardSearch(None,time.monotonic()+6)
class Test(unittest.TestCase):
 def test_prefix(self):
    self.assertFalse(list(endgame.boards(1<<11,1,(1,1))))
    fixed=(1<<13)|(1<<16)
    self.assertFalse(list(endgame.boards(fixed,2,(14,14))))
    self.assertEqual(list(endgame.boards(fixed,2,(17,17))),[((1<<17)-1,1.)])
    self.assertFalse(list(endgame.boards(1<<13,2,(12,12))))
    self.assertEqual(occupied_minimum(state_for([], [dict(x=12,y=10,w=1,h=1)],10).space),120)
 def test_holes(self):
    anchors=tuple((i,1,1,1) for i in range(1,13) if i not in (2,4))
    plans=endgame.enumerate_space(anchors,((ones[0],),)*10,(two,),1,(12,12),(),catalog_weights(0),(),work())
    self.assertEqual(plans,[])
 def test_anchor(self):
    plans=endgame.enumerate_space(((2,1,0,0),),((two,),),(),1,(2,2),(),catalog_weights(0),(),work())
    self.assertEqual({pos for slots,pos,p in plans},{(0,)})
 def test_exact(self):
    facts=(('全部/总价',int(PRICE[ones[0]]),int(PRICE[ones[0]])),)
    parts=endgame.identities([((ones,),(2,),1.)],catalog_weights(0),facts,1,work())
    self.assertTrue(all(v==PRICE[ones[0]] for v in parts[0][0]))
    self.assertEqual(len(parts[0][0]),sum(PRICE[list(ones)]==PRICE[ones[0]]))
 def test_two_layouts_with_sampled_identities(self):
    from auction.solver import inference
    from auction.solver.live import layout_weights
    from auction.ui import ladder
    item=ITEMS[ones[0]]
    # The two remaining cells can contain either a horizontal item or two singles.
    state=state_for([dict(scope='全部',kind='占格',value='3')],
                    [dict(x=1,y=1,w=1,h=1,id=item['id'])],1,turn=4)
    exact=work()
    sample_board(state,exact,exact.deadline)
    expected=layout_weights(exact.result.trace,exact.result.samples[1])
    self.assertEqual(len(expected),2)
    with patch.object(endgame,'identities',return_value=None),patch.object(inference,'convolve',return_value=None):
        job=work()
        sample_board(state,job,job.deadline)
    d=job.result.distribution
    self.assertEqual(d.reliability_source,'布局穷举·物品抽样')
    self.assertFalse(ladder.suppress(d,2))
    self.assertLessEqual(d.layout_ess,2.)
    self.assertEqual(len(d.layout_detail),2)
    for key,(mass,ess) in zip(sorted(expected),d.layout_detail):
        self.assertAlmostEqual(mass,expected[key],places=10)
        self.assertGreater(ess,50)

 def test_only_one_possible_item(self):
    from auction.ui import ladder
    item=ITEMS[ones[0]]
    state=state_for([dict(scope='全部',kind='占格',value='1')],
                    [dict(x=1,y=1,w=1,h=1,id=item['id'])],1,turn=4)
    job=work()
    sample_board(state,job,job.deadline)
    d=job.result.distribution
    self.assertEqual((job.result.draws,d.ess,d.layout_ess),(1,1.,1.))
    self.assertFalse(ladder.suppress(d,job.result.layouts))
    self.assertEqual(d.steps,((item['price'],1.),))

 def test_full(self):
    state=state_for([dict(scope='全部',kind='占格',value='1')],[dict(x=1,y=1,w=1,h=1)],1,turn=4)
    job=work();sample_board(state,job,job.deadline)
    self.assertEqual(job.result.distribution.reliability_source,'布局与物品穷举')
    verify(job.result,job.info)
    self.assertEqual(job.result.draws,len(ones))
    with tempfile.TemporaryDirectory() as temp:
        folder=Path(temp)
        audit3.save(folder,'sample',job.result,job.info,None)
        self.assertIn('1行1列',audit3.describe(folder/'sample.npz'))
        d=job.result.distribution
        v=Display('最终拍卖',steps=d.steps,red_mix=d.red_mix,split=d.split,ess=d.ess,reliability_source=d.reliability_source)
        write_replay(folder/'a.json',[v])
        self.assertEqual(load_replay(folder/'a.json')[0].split,d.split)
 def test_mip(self):
    r=grouped_price_draws(((1,1,1,1),),(ones,),ones,1,(('全部/占格',1,1),),catalog_weights(0),1,time.monotonic()+5,np.random.default_rng(5))
    self.assertIsNotNone(r)
    _,v,m,z,(ids,pos)=r
    self.assertEqual(pos,(0,))
    np.testing.assert_array_equal(PRICE[ids].sum(axis=1),v)
 def test_ess(self):
    job=work()
    job.publish(np.array([1,2,3]),np.array([1.,2.,3.]),'test',2,np.array([0,0,2]))
    d=job.result.distribution
    self.assertAlmostEqual(d.ess,36/14)
    self.assertEqual(d.split[1],(2,.5,((3,1.),)))
 def test_room(self):
    with tempfile.TemporaryDirectory() as temp,patch.object(audit3,'ROOT',Path(temp)):
        dest=Path(temp)/'game';dest.mkdir()
        w=catalog_weights(50000)
        audit3.dump(dest/'gt.json',dict(entry=50000,confirmed=True,counts=[16,11,4,3,1]))
        out=audit3.adjust(w,50000)
        self.assertAlmostEqual(w.sum(),out.sum())
        self.assertGreater(out[GRADE==0].sum(),w[GRADE==0].sum())
        self.assertIs(w,audit3.adjust(w,100000))
if __name__=='__main__':unittest.main()
