"""Check that simulation results are consistent with recorded constraints."""
import numpy as np
from auction.solver.trials import PRICE,GRADE,compatible_trials,rectangle
from auction.solver.space import ITEMS

def verify(r,info):
    offset=0
    for ids,pos in r.trace:
        sl=slice(offset,offset+len(ids));offset+=len(ids)
        assert np.array_equal(PRICE[ids].sum(1),r.samples[0][sl])
        assert np.array_equal((GRADE[ids]==4).sum(1),r.reds[sl])
        assert compatible_trials(ids.T,info['facts'],len(info['anchors'])).all()
        used=0
        for j,k in zip(ids[0],pos):
            a=ITEMS[j];b=rectangle(k%12,k//12,a['w'],a['h'])
            assert not used&b and b.bit_length()<=12*info['rows'] and k%12+a['w']<=12
            used|=b
        assert not used & (used+1), "non-contiguous occupancy"
    assert offset==r.draws
