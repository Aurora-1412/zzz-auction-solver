from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from auction.ui import ladder
from auction.app import Calculator
from auction.solver.model import state_for,bounds,tile_key,current_distribution
from auction.history.replay import Display,write_replay,load_replay

class Checks(unittest.TestCase):
 def test_red(self):
    steps=((100,1.),(200,.6))
    mix=ladder.red_mix(steps,[100,200,200,300],[4,1,3,2],[0,1,2,3])
    self.assertEqual(mix[1],((1,1/6),(2,.5),(3,1/3)))
    self.assertIn('2红 50.0%',ladder.rows(steps,True,mix))
    self.assertIn('0红 40.0%',ladder.rows(steps,mix=mix,detail=True))
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/'sample.json'
        write_replay(path,[Display('最终拍卖',steps=steps,red_mix=mix)])
        self.assertEqual(load_replay(path)[0].red_mix,mix)
 def test_mass(self):
    d=ladder.curve([1050000,480000,480000],[2,1,1])
    self.assertEqual(ladder.select(d),((480000,1.),(1050000,.5)))
    self.assertEqual([ladder.chance(d,t) for t in (480000,480001,1050000,1050001)],[1.,.5,.5,0.])
    self.assertIsNone(ladder.curve([],[]))
 def test_atoms(self):
    d=current_distribution([200,350,800],[3,5,2],'test')
    self.assertEqual([t for t,_ in d.steps],[200,350,800])
    self.assertNotIn(d.mean,[t for t,_ in d.steps])
 def test_pin(self):
    c=Calculator()
    c.locks=ladder.parse("A 件数 13\nA 占格 19\n收藏纪念 单件均价 480,000\n全部 占格最多单价 480000",('A','全部','收藏纪念'))
    stats=ladder.merge([dict(scope='A',kind='件数',value='12')],c.locks)
    self.assertEqual(len(stats),4)
    facts=state_for(stats,[],10).facts
    for a,b,v in c.locks:self.assertIn((a+'/'+b,float(v),float(v)),facts)
    c.next_game()
    self.assertFalse(c.locks)
 def test_contradiction(self):
    self.assertIsNone(bounds((),(('A/件数',13,13),('A/占格',12,12)),10))
    with self.assertRaises(ValueError):ladder.parse('A 件数 13\nA 件数 2',('A',))
 def test_peak(self):
    t=tile_key(dict(w=4,h=3,cat='收藏纪念'))
    self.assertIsNone(bounds((t,),(('全部/占格最多单价',300,300),),10))
    self.assertIsNotNone(bounds((t,),(('全部/占格最多单价',480000,480000),),10))
 def test_auction(self):
    d=ladder.curve([300000,600000],[1,3])
    r=ladder.bids(d,50000,dict(step=250000,highest=250000),50000,700000)
    self.assertIn('500,000    75.0%',r)
    self.assertNotIn('750,000',r)
 def test_replay(self):
    with TemporaryDirectory() as tmp:
        file=Path(tmp)/'test.json'
        v=Display('最终拍卖',steps=((100,1.),(200,.2)))
        write_replay(file,[v])
        self.assertEqual(load_replay(file)[0].steps,v.steps)
if __name__=='__main__':unittest.main()
