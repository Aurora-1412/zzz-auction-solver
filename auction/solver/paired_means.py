"""Conditional proposals for two disjoint means on a small exhaustive cover."""
from time import monotonic
import numpy as np
from auction.solver.trials import PRICE, GRADE, compatible_trials
from auction.solver.rooms import red_count_weight
from auction.solver.means import make_sampler, combine


def projection(tables,side,params,pairs,rng,size,check):
    """DP on (units, subtotal / 50). Retain all targets, including rare ones.
    -1 means this slot does not belong to the projected category.
    """
    units=np.r_[params[1],0]
    prices=np.r_[PRICE//50,0]
    active=[]
    for j,t in enumerate(tables):
        if t[side] is None:continue
        ids,cdf=t[side]
        active.append((j,ids,np.diff(np.r_[0.,cdf]),units[ids],prices[ids]))
    maximum=sum(int(u.max()) for _,_,_,u,_ in active)
    targets=[(n,v//50) for n,v in pairs if n<=maximum]
    if not targets:return None
    cap=max(v for n,v in targets)
    count=max(n for n,v in targets)
    if cap>110000 or (count+1)*(cap+1)*len(active)>110_000_000:raise TimeoutError
    mask=(1<<(cap+1))-1
    # Prefix reachability. Each bit represents one subtotal.
    levels=[{0:1}]
    for _,_,_,u,v in active:
        check()
        nxt={}
        for step,cost in set(zip(map(int,u),map(int,v))):
            if cost>cap:continue
            for n,bits in levels[-1].items():
                if n+step<=count:
                    nxt[n+step]=nxt.get(n+step,0)|((bits<<cost)&mask)
        levels.append({k:b for k,b in nxt.items() if b})
    goals={}
    for n,v in targets:
        if (levels[-1].get(n,0)>>v)&1:goals[n]=goals.get(n,0)|(1<<v)
    if not goals:return None
    levels[-1]=goals
    # Intersect with backward reachability before building probability tables.
    for k in reversed(range(len(active))):
        check()
        u,v=active[k][-2:]
        prev={}
        for step,cost in set(zip(map(int,u),map(int,v))):
            for n,bits in levels[k+1].items():
                hit=(bits>>cost)&levels[k].get(n-step,0)
                if hit:prev[n-step]=prev.get(n-step,0)|hit
        levels[k]=prev
    stride=cap+1+int(PRICE.max()//50)
    def keys(level):
        parts=[]
        for n,bits in sorted(level.items()):
            buf=bits.to_bytes((bits.bit_length()+7)//8,'little')
            parts.append(n*stride+np.flatnonzero(np.unpackbits(np.frombuffer(buf,np.uint8),bitorder='little')))
        return np.concatenate(parts)
    # Sum the probability of all suffixes. Keep the mapping to back-sample
    # original identities, including different items that have equal prices.
    edges=[]
    dest=keys(goals)
    mass=np.ones(len(dest))
    cells=0
    for k in reversed(range(len(active))):
        check()
        j,ids,w,u,v=active[k]
        src=keys(levels[k])
        cells+=len(src)*len(ids)
        if cells>1600000:raise TimeoutError
        query=src[:,None]+(u.astype(np.int64)*stride+v)[None,:]
        ix=np.searchsorted(dest,query)
        hit=np.r_[dest,-1][ix]==query
        probs=np.where(hit,np.r_[mass,0.][ix]*w,0.)
        cdf=np.cumsum(probs,axis=1)
        mass=cdf[:,-1].copy()
        if np.any(mass<=0):raise TimeoutError
        edges.append((j,ids,ix,cdf/mass[:,None]))
        dest=src
    pos=np.zeros(size,np.int32)
    picked=np.full((len(tables),size),-1,np.int16)
    for j,ids,ix,cdf in reversed(edges):
        check()
        col=(cdf[pos]<=rng.random((size,1))).sum(1)
        picked[j]=ids[col]
        pos=ix[pos,col]
    return picked,float(mass[0])


def sample(plans,weights,facts,visible,domains,job,end,size=4096,seed=7315):
    if not plans or len(domains)!=2 or len(plans)>16:return None
    # All other facts are tested jointly after projection, even if redundant.
    sampler=make_sampler(facts,weights,144,visible,domains,project_only=True)
    if not sampler:return None
    deadline=min(end-.35,monotonic()+1.5)
    def check():
        job.check()
        if monotonic()>deadline:raise TimeoutError
    rng=np.random.default_rng(seed)
    out=[]
    try:
        for slots,pos,prior in plans:
            check()
            tables=[sampler.slot(g) for g in slots]
            if any(t is None for t in tables):return None
            sides=[]
            for i,pairs in enumerate(domains.values()):
                draw=projection(tables,i,sampler.params[i],pairs,rng,size,check)
                if draw is None:break
                sides.append(draw)
            if len(sides)<2:continue
            (a,pa),(b,pb)=sides
            ids,mass=combine(tables,a,b,rng)
            keep=(mass>0)&compatible_trials(ids,facts,visible)
            if not keep.any():continue
            ids=ids[:,keep].T.copy()
            reds=(GRADE[ids]==4).sum(1)
            # Same proposal count per layout, including collisions and rejects.
            mass=mass[keep]*(prior*pa*pb/size)*red_count_weight(reds)
            out.append((PRICE[ids].sum(1),mass,reds,ids,pos))
        check()
    except TimeoutError:
        return None  # Never publish a partially traversed set of layouts.
    return out
