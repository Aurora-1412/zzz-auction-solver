"""Bounded exact cover. Bits run left to right, then top to bottom."""
from itertools import combinations,product
from math import prod,comb
from time import monotonic
import numpy as np
from auction.solver.trials import rectangle,shape_groups,compatible_trials,GRADE,PRICE
from auction.solver.space import bottom_empty_weight
from auction.solver.rooms import red_count_weight

def boards(fixed,rows,area):
    lower=max(1,int(np.ceil(area[0])),int(fixed).bit_length())
    for size in range(lower,min(rows*12,int(area[1]))+1):
        yield (1<<size)-1,1.


def enumerate_space(anchors,pools,hidden,rows,area,facts,weights,history,control,seconds=.65):
    end=monotonic()+seconds
    fixed=0; slots=list(pools);spots=[];pending=[]
    for i,(x,y,w,h) in enumerate(anchors):
        block=rectangle(x-1,y-1,w or 1,h or 1)
        if block&fixed:return []
        fixed|=block
        spots.append((y-1)*12+x-1)
        if not w:pending.append(i)
    limits={k:(lo,hi) for k,lo,hi in facts}
    low,high=limits.get('全部/件数',(0,rows*12))
    extended=min(area[1],rows*12)-fixed.bit_count()>20
    if extended and (pending or high-len(slots)>10 or len(slots)<12):return None
    out=[]; count=0
    options={}
    for i in pending:
        x,y=anchors[i][:2];options[i]=[]
        for (w,h),g in shape_groups(pools[i]):
            for a in range(max(0,x-w),min(x,13-w)):
                for b in range(max(0,y-h),min(y,rows+1-h)):
                    mask=rectangle(a,b,w,h)^(1<<spots[i])
                    if not mask&fixed:options[i].append((mask,g,b*12+a,weights[list(g)].sum()/(w*h)))
    pending.sort(key=lambda i:len(options[i]))
    shapes=[(w,h,g,weights[list(g)].sum()) for (w,h),g in shape_groups(hidden)]
    from auction.solver.inference import min_pieces
    dimensions=tuple((w,h) for w,h,g,m in shapes)
    # Clipping a feasible packing at any row boundary can only shorten pieces.
    # Solve the relaxed prefix once before varying the total occupied area.
    from functools import lru_cache
    clipped=tuple(sorted({(w,j) for w,h in dimensions for j in range(1,h+1)},key=lambda t:-t[0]*t[1]))
    @lru_cache(maxsize=30000)
    def prefix(mask,budget):
        if not mask:return True
        if budget<=0 or mask.bit_count()>12*budget:return False
        if prefix.cache_info().misses%256==0:
            control.check()
            if monotonic()>end:raise TimeoutError
        y,x=divmod((mask&-mask).bit_length()-1,12)
        for w,h in clipped:
            if x+w<=12:
                m=rectangle(x,y,w,h)
                if m&mask==m and prefix(mask^m,budget-1):return True
        return False
    def walk(free,k,p):
        nonlocal count
        count+=1
        if count%128==0:
            control.check()
            if monotonic()>end or len(out)>30000:raise TimeoutError
        if len(slots)>high or len(slots)+free.bit_count()<low:return
        if k<len(pending):
            i=pending[k]
            fits=[v for v in options[i] if v[0]&free==v[0]]
        elif free:
            if len(slots)+min_pieces(free,dimensions)>high:return
            pos=(free&-free).bit_length()-1
            y,x=divmod(pos,12)
            fits=[]
            for w,h,g,m in shapes:
                if x+w<=12 and y+h<=rows:
                    mask=rectangle(x,y,w,h)
                    if mask&free==mask:fits.append((mask,g,pos,m))
        else:
            out.append((tuple(slots),tuple(spots),p))
            return
        denom=sum(v[3] for v in fits)
        if k>=len(pending) and fits and getattr(control,'prior_mass',None):
            denom=control.prior_mass(free)
        for mask,g,pos,m in fits:
            if m<=0:continue
            if k<len(pending):
                slots[i]=g;spots[i]=pos
                walk(free^mask,k+1,p*m/denom)
            else:
                slots.append(g);spots.append(pos)
                walk(free^mask,k+1,p*m/denom)
                slots.pop();spots.pop()
    try:
        if extended:
            for row in range((fixed.bit_length()+11)//12,rows):
                if not prefix(((1<<(12*row))-1)^fixed,int(high)-len(slots)):
                    area=(area[0],min(area[1],row*12))
                    break
        from auction.solver.space import DEFAULT_EMPTY_CELLS
        for board,p in boards(fixed,rows,area):
            excess=max(0,rows*12-board.bit_count()-DEFAULT_EMPTY_CELLS)/12
            p/=1+excess**2
            walk(board^fixed,0,p*bottom_empty_weight(board,history))
    except TimeoutError:return None
    return out

def identities(layouts,weights,facts,visible,control):
    if len(layouts)>1500 or sum(prod(map(len,s)) for s,_,_ in layouts)>50000:return None
    result=[]
    for idx,(slots,positions,prob) in enumerate(layouts):
        if idx%8==0:control.check()
        picks=np.array(list(product(*slots)),dtype=np.int16).T
        valid=compatible_trials(picks,facts,visible)
        if not valid.any():continue
        picks=picks[:,valid]
        red=(GRADE[picks]==4).sum(axis=0)
        mass=prob*red_count_weight(red)
        for g,ids in zip(slots,picks):
            if len(g)>1:mass*=weights[ids]/weights[list(g)].sum()
        result.append((PRICE[picks].sum(axis=0),mass,red,picks.T.copy(),positions))
    return result
