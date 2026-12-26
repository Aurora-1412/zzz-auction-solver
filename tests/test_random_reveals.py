import unittest
from unittest.mock import patch

from auction.app import Calculator, TEXT
from auction.recognition.peak_reveal import RepeatReveal


class RandomRevealTests(unittest.TestCase):
    @patch('auction.app.solve_board')
    def test_two_known_and_three_new_outlines_leave_total_open(self, _solve):
        calc = Calculator()
        self.addCleanup(calc.ranking.close)
        before = [dict(x=i % 12 + 1, y=i // 12 + 1, w=0, h=0, q='B',
                       cat='', id=0, dashed=True, confirmed_dashed=True)
                  for i in range(16)]
        after = [dict(m, w=1, h=1, dashed=False, confirmed_dashed=False)
                 if i < 2 else m for i, m in enumerate(before)]
        after.extend(dict(x=x, y=2, w=1, h=1, q='', cat='', id=0)
                     for x in (5, 6, 7))
        card = dict(slot=3, id=2205, text=TEXT[2205], cost=3000)
        for marks, bought in [(before, False), (after, True)]:
            frame = dict(stage='线索购买', turn=2, rows=10, board_complete=True,
                         spent=None, wallet=None, stats=[], text=[], marks=marks,
                         offers=[dict(card, obtained=bought)])
            for _ in range(2):
                calc.feed(frame)
        state = calc.last_input8
        self.assertEqual(len(state.tiles), 19)
        self.assertEqual(state.space.draws, 5)
        self.assertIsNone(state.space.covered_count)
        self.assertNotIn('全部/件数', {key for key, _, _ in state.facts})
        calc.locks = (('全部', '件数', '38'),)
        calc.feed(frame)
        self.assertIn(('全部/件数', 38, 38), calc.last_input8.facts)

    def test_unchanged_random_category_auction_does_not_count_board(self):
        tracker = RepeatReveal()
        marks = [dict(x=x, y=1, w=1, h=1, illustrated=True) for x in range(1, 7)]
        for t in (0, 1, 4):
            card = dict(slot=1, id=2405, won=t > 0, who=1)
            frame = dict(stage='线索拍卖', captured=t, offers=[card])
            tracker.observe(frame, 2, marks, True, TEXT)
        self.assertNotIn('全部', tracker.counts)
