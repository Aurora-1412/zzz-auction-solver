import unittest
from unittest.mock import patch

import numpy as np

from auction.recognition import vision
from auction.recognition.category_evidence import CategoryReveals
from auction.solver.live import premium_summary
from auction.solver.trials import GRADE, ITEMS, PRICE, partial_trials


class RevealPricingTests(unittest.TestCase):
    def test_bright_empty_texture_requires_unobstructed_board(self):
        image=np.full((800,1280,3),20,np.uint8)
        image[:,::4,:]=24
        image[:,1::4,:]=24
        self.assertTrue(vision.complete_board(image,10,[]))
        image[218:224,200:205]=120
        self.assertFalse(vision.complete_board(image,10,[]))
        image[:]=22
        self.assertFalse(vision.complete_board(image,10,[]))

    def test_triangle_requires_agreement(self):
        with patch.object(vision,'icon_mask',return_value=None), patch.object(vision,'match_category') as match:
            match.side_effect=['','战术装备','战术装备']
            self.assertEqual(vision.category_at(None,{},0,0,1,1,14),'战术装备')
            match.side_effect=['','战术装备','日用服饰','']
            self.assertEqual(vision.category_at(None,{},0,0,1,1,14),'')

    def test_coverage_requires_stable_complete_frames(self):
        tracker=CategoryReveals()
        marks=[dict(x=1,y=1,w=2,h=3,q='Z',cat='收藏纪念',id=0)]
        for complete,verified in [(False,False),(True,False),(True,True)]:
            tracker.observe(dict(stage='最终拍卖',rows=10,board_complete=complete),'南宫羽',4,marks,marks)
            _,stats,_=tracker.infer(marks,[])
            self.assertEqual(any(s['scope']=='收藏纪念' and s['kind']=='隐藏件数'
                                 and s['value']=='0' for s in stats),verified)

    def test_conditional_draw_preserves_mass_and_visible_slot(self):
        def single(cat):
            return next(i for i,t in enumerate(ITEMS) if t['cat']==cat and t['w']==t['h']==1)
        seen,other=single('珠宝饰品'),single('日用服饰')
        weights=np.ones(len(ITEMS))
        weights[seen]=3
        trace=[]
        _,_,mass=partial_trials(((1,1,1,1),),((seen,),),(seen,other),
            (('珠宝饰品/隐藏件数',0,0),('全部/占格',3,3)),np.array([[3]]),
            weights,(),conditional=True,board_only=True,trace=trace)
        self.assertTrue((trace[0][0][:,0]==seen).all())
        self.assertTrue((trace[0][0][:,1:]==other).all())
        self.assertAlmostEqual(mass.sum(),.25**2)

    def test_grade_summary_uses_weights_across_different_layouts(self):
        gold,red=[np.flatnonzero(GRADE==g)[0] for g in (3,4)]
        trace=[(np.array([[gold,red],[red,red]]),(0,1)),(np.array([[gold]]),(0,))]
        summary=premium_summary(trace,np.array([.25,.25,.5]))
        self.assertEqual(summary,(('S',.75,round(.75*PRICE[gold])),('Z',.75,round(.75*PRICE[red]))))
