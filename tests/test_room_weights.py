import unittest
from auction.solver.model import state_for, sample_key, with_red_count, LOW_GOLD_BANK

class RoomWeightTests(unittest.TestCase):
    def test_new_room_keeps_item_weights_for_rare_counts(self):
        state=state_for([],[],10,entry=50000)
        for count in (0,1,2,3):
            with self.subTest(count=count):
                branch=with_red_count(state,count)
                self.assertIsNotNone(branch)
                self.assertEqual(sample_key(branch),50000)
                self.assertIn(('Z/件数',count,count),branch.facts)

    def test_rich_room_retains_low_gold_profile(self):
        state=state_for([],[],10,entry=100000)
        low=state._replace(facts=(('S/件数',3,3),('Z/件数',4,4)))
        self.assertEqual(sample_key(low),LOW_GOLD_BANK)
        self.assertEqual(sample_key(state_for([],[],10)),0)
