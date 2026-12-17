import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from auction.app import Calculator,Panel
from auction.solver.model import current_distribution
from auction.history.replay import Display
from dataclasses import replace
from auction.ui import ladder

class CountTests(unittest.TestCase):
 def test_clicked_zero(self):
    calc=Calculator();calc.locks=(('A','件数','7'),)
    bar=SimpleNamespace(reader=calc,red_input=Mock(),red_error=Mock(),render=Mock())
    bar.select_red=lambda n:Panel.select_red(bar,n)
    bar.select_red(0);bar.red_input.insert.assert_called_with(0,'0')
    bar.red_input.get.return_value=''
    Panel.apply_red_input(bar)
    self.assertEqual(calc.manual_red,0)
    self.assertIn(('Z','件数','0'),calc.locks)
    bar.select_red(None);self.assertEqual(calc.locks,(('A','件数','7'),))
    calc.manual_red=0;calc.next_game();self.assertIsNone(calc.manual_red)
 def test_bought(self):
    f=dict(scope='A',kind='件数',value='7',owner='1P')
    card=dict(text='所有A级藏品的总数量为7件。',obtained=True)
    self.assertEqual(ladder.confirm_bought(dict(offers=[card]),[f]),[f])
    self.assertFalse(ladder.confirm_bought(dict(offers=[card]),[dict(f,value='1')]))
    self.assertFalse(ladder.confirm_bought(dict(offers=[dict(card,obtained=False)]),[f]))
 def test_no_guess(self):
    d=current_distribution([100,200],[1,2],'可行摆放粗估')
    self.assertTrue(ladder.suppress(replace(d,ess=2803,layout_ess=10.9),11))
    self.assertFalse(ladder.suppress(replace(d,reliability_source='本盘组合推演',ess=1,layout_ess=1),1))
    for exact in ('布局与物品穷举','布局穷举·价格卷积'):
        self.assertFalse(ladder.suppress(replace(d,reliability_source=exact,ess=1,layout_ess=1),1))
    partial=replace(d,reliability_source='布局穷举·物品抽样',layout_ess=1)
    self.assertFalse(ladder.suppress(replace(partial,ess=90),1))
    self.assertFalse(ladder.suppress(replace(partial,ess=12),1))
 def test_active(self):
    s=ladder.active_facts((('Z/件数',0,0),('A/件数',7,7),('B/占格',48,48)),(('Z','件数','0'),))
    for part in ('锁Z0件','A7件','B48格'):self.assertIn(part,s)
if __name__=='__main__':unittest.main()
