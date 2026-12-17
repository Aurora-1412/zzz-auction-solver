"""Discrete support, bounded geometry and price marginalization for the live estimator."""
from functools import lru_cache
from time import monotonic
import numpy as np
from auction.solver.trials import AREA, PRICE, GRADE, catalog_mask, compatible_trials, rectangle
from auction.solver.space import ITEMS
from auction.solver.rooms import red_count_weight

@lru_cache(maxsize=1024)
def support(units, count, target):
    """Possible single contributions in a multiset with exact cardinality and sum."""
    if count<=0 or target<0 or not units:return frozenset()
    if count*min(units)>target or count*max(units)<target:return frozenset()
    # Bit k means k is reachable after adding one more item. Prices use 50-coin ticks.
    bits=1
    cap=(1<<(target+1))-1
    for _ in range(count-1):
        nxt=0
        for u in units:
            if u<=target:nxt|=bits<<u
        bits=nxt&cap
        if not bits:return frozenset()
    return frozenset(u for u in units if u<=target and (bits>>(target-u))&1)

def prune(facts,pools,allowed):
    """Prune only impossible identities. Preserve all ties and all positive group mass."""
    from auction.solver.groups import BoardInfeasible
    known={k:int(lo) for k,lo,hi in facts if lo==hi and int(lo)==lo}
    allowed=allowed.copy()
    for k,v in known.items():
        if k=='全部/占格最多单件占格':allowed &= AREA<=v
        if k=='全部/最高品质':allowed &= GRADE<=v
    constraints=[]
    for k,n in known.items():
        scope,kind=k.split('/')
        if kind!='件数':continue
        mask=catalog_mask(scope)
        if mask is None:continue
        if not n:allowed &= ~mask
        for kind,field,scale in [('占格',AREA,1),('总价',PRICE,50)]:
            total=known.get(scope+'/'+kind)
            if total is None:continue
            if total%scale:raise BoardInfeasible
            if total//scale>100000 or n>144:continue
            constraints.append((mask,n,field//scale,total//scale))
    # A known slot with a unique contribution consumes part of the budget.
    # Other visible slots and the hidden pool share the remaining budget.
    avail=[tuple(i for i in pool if allowed[i]) for pool in pools]
    hidden=allowed.copy()
    for mask,n,units,target in constraints:
        fixed=set()
        for j,g in enumerate(avail):
            if not g:raise BoardInfeasible
            u=units[g[0]]
            if all(mask[i] and units[i]==u for i in g):
                fixed.add(j);n-=1;target-=int(u)
        if n<0 or target<0 or (not n and target):raise BoardInfeasible
        options=tuple(map(int,np.unique(units[mask&allowed])))
        feasible=support(options,n,target)
        if n and not feasible:raise BoardInfeasible
        keep=~mask|np.isin(units,list(feasible))
        hidden &= keep
        avail=[g if j in fixed else tuple(i for i in g if keep[i]) for j,g in enumerate(avail)]
    if any(not g for g in avail):raise BoardInfeasible
    return tuple(avail),hidden

LEFT=sum(1<<(12*r) for r in range(12))
RIGHT=LEFT<<11
@lru_cache(maxsize=16384)
def components(free):
    parts=[]
    while free:
        part=free&-free
        while True:
            larger=part| (free & (((part&~RIGHT)<<1)|((part&~LEFT)>>1)|(part<<12)|(part>>12)))
            if larger==part:break
            part=larger
        parts.append(part)
        free^=part
    return tuple(parts)

@lru_cache(maxsize=32768)
def min_pieces(free,shapes):
    if not free:return 0
    if not shapes:return 1000
    parts=components(free)
    if len(parts)>1:return sum(min_pieces(p,shapes) for p in parts)
    if free.bit_count()>12:
        largest=max(w*h for w,h in shapes)
        return (free.bit_count()+largest-1)//largest
    y,x=divmod((free&-free).bit_length()-1,12)
    best=1000
    for w,h in shapes:
        if x+w>12:continue
        m=rectangle(x,y,w,h)
        if m&free==m:best=min(best,1+min_pieces(free^m,shapes))
    return best

def convolve(plans,weights,facts,visible,control,seconds=.18):
    """Sum independent identities inside each layout. Merge only equivalent partial sums.
    Trace rows are representative legal assignments, not independent draws.
    """
    if len(plans)>128:return None
    deadline=monotonic()+seconds
    features=[]
    for key,lo,hi in facts:
        scope,kind=key.split('/')
        m=catalog_mask(scope)
        if m is None:return None
        if kind in ('件数','单件均价'):features.append(m.astype(int))
        if kind in ('占格','每格均价','轮廓占格'):features.append(m*AREA)
        if kind in ('总价','每格均价','单件均价'):features.append(m*PRICE)
        if kind not in ('件数','占格','轮廓占格','总价','单件均价','每格均价'):return None
    values=np.stack([PRICE,GRADE==4,*features],axis=1)
    keys=[tuple(map(int,v)) for v in values]
    out=[];work=0
    for slots,pos,p in plans:
        if not slots:return None
        states={(0,)*values.shape[1]:(p,())}
        for g in slots:
            control.check()
            if monotonic()>deadline:return None
            choices={}
            denom=weights[list(g)].sum()
            if not denom:return None
            for i in g:
                k=keys[i]
                choices[k]=(choices.get(k,(0,None))[0]+weights[i]/denom,i)
            work+=len(states)*len(choices)
            if work>100000:return None
            merged={}
            for k,(mass,path) in states.items():
                for v,(chance,i) in choices.items():
                    key=tuple(a+b for a,b in zip(k,v))
                    merged[key]=(merged.get(key,(0,None))[0]+mass*chance,path+(i,))
            states=merged
        ids=np.array([path for mass,path in states.values()],dtype=np.int16)
        good=compatible_trials(ids.T,facts,visible)
        if good.any():
            ids=ids[good]
            reds=(GRADE[ids]==4).sum(1)
            mass=np.array([mass for mass,path in states.values()])[good]*red_count_weight(reds)
            out.append((PRICE[ids].sum(1),mass,reds,ids,pos))
    return out
