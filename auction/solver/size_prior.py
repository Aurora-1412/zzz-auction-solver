"""Room-specific footprint frequencies for board sampling."""
import json
import numpy as np
from auction.history import archive as audit3

def calibrated(weights,entry,anchors,rows):
    if entry not in (50000,100000):
        return weights
    keys=[(audit3.GR.index(i['q']),i['w']*i['h']) for i in audit3.ITEMS]
    lookup={k:j for j,k in enumerate(sorted(set(keys)))}
    observations=np.zeros(len(lookup))
    games=0
    for path in audit3.ROOT.glob('*/gt.json'):
        try:
            rec=json.loads(path.read_text('utf8'))
            if rec.get('confirmed') is not True or rec.get('entry')!=entry:
                continue
            areas=rec['areas']
            if len(areas)!=5 or list(map(len,areas))!=rec['counts']:
                continue
            if not 0<sum(map(sum,areas))<=144:
                continue
            bins=[lookup[q,a] for q,row in enumerate(areas) for a in row]
            observations+=np.bincount(bins,minlength=len(lookup))
            games+=1
        except (ValueError,KeyError,OSError,TypeError,AttributeError):
            continue
    if not games:
        return weights
    area=np.array([a for _,a in keys])
    freq=np.bincount(area,weights=weights)/weights.sum()
    hist=np.zeros_like(freq)
    for (_,a),index in lookup.items():
        hist[a]+=observations[index]
    # 16 pseudo-items keep rare or unseen footprints possible.
    ratio=16+np.divide(hist[area],freq[area],out=np.zeros_like(weights,dtype=float),where=freq[area]>0)
    # Approximate how many starts the first-free-cell proposal loses.
    # A dashed clue blocks only its anchor for other placements.
    occupied={(x+i,y+j) for x,y,w,h in anchors for i in range(max(w,1)) for j in range(max(h,1))}
    def correction(w,h):
        total=(13-w)*(rows+1-h)
        fits=sum(all((x+i,y+j) not in occupied for i in range(w) for j in range(h)) for y in range(1,rows+2-h) for x in range(1,14-w))
        return min(12,(total+1)/(fits+1))
    shapes=[(i['w'],i['h']) for i in audit3.ITEMS]
    factor={k:correction(*k) for k in set(shapes)}
    # Tilt towards larger pieces when many small pieces are already visible.
    mean=(hist@np.arange(len(hist)))/hist.sum()
    deficit=sum(mean-w*h for x,y,w,h in anchors if w*h)
    exponent=np.clip(1+deficit/(rows*2),.5,2.)
    # Preserve relative weights within each orientation, with no hard count cutoff.
    result=weights*ratio*area**exponent*np.array([factor[k] for k in shapes])
    return result*(weights.sum()/result.sum())
