import unittest,tempfile
from unittest.mock import patch
from pathlib import Path
import numpy as np
from auction.history import archive as audit3
from auction.solver import size_prior
from auction.solver.trials import matched_picks,AREA
from auction.solver.model import catalog_weights

class SizeTests(unittest.TestCase):
    def test_size(self):
        w=catalog_weights(50000)
        with tempfile.TemporaryDirectory() as tmp,patch.object(audit3,'ROOT',Path(tmp)):
            p=Path(tmp)/'game'/'gt.json'
            p.parent.mkdir()
            gt=dict(confirmed=True,entry=50000,counts=[2,0,0,0,0],areas=[[1,6],[],[],[],[]])
            def run(**changes):
                audit3.dump(p,{**gt,**changes})
                return size_prior.calibrated(w,50000,[(2,1,0,0),(6,3,1,1)],10)
            for bad in [dict(entry=100000),dict(confirmed=False),dict(areas=[]),dict(counts=[3,0,0,0,0])]:
                np.testing.assert_array_equal(run(**bad),w)
            v=run()
            self.assertAlmostEqual(w.sum(),v.sum())
            self.assertTrue(np.all(v>0))
            self.assertGreater(v[AREA==6].sum(),w[AREA==6].sum())
            for i in set((j['w'],j['h']) for j in audit3.ITEMS):
                idx=[k for k,j in enumerate(audit3.ITEMS) if (j['w'],j['h'])==i]
                self.assertLess(np.ptp(v[idx]/w[idx]),1e-8)

    def test_average_nonempty(self):
        mask=np.array([False,True])
        slots=[(0,1)]*2
        cdfs={slots[0]:(np.arange(2),np.array([.5,1.]))}
        for f in (np.zeros((1,2),int),np.array([[0,1]])):
            r=matched_picks(slots,cdfs,f,np.array([0]),np.random.default_rng(7),2048,512,mask)
            if f.any():
                self.assertIsNone(r)
            else:
                picks,mass=r
                self.assertTrue(mask[picks].any(0).all())
                self.assertAlmostEqual(mass.mean(),.75,delta=.04)
