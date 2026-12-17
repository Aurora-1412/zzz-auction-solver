"""Marginalize a known grade subtotal over compatible catalog identities."""
from functools import lru_cache
import numpy as np

def fixed_pair(facts,grades):
    exact={key:int(low) for key,low,high in facts if low==high and int(low)==low}
    pairs=[(i,exact[g+'/占格'],exact[g+'/总价']) for i,g in enumerate(grades)
           if g+'/占格' in exact and g+'/总价' in exact]
    return min(pairs,key=lambda row:row[1],default=None)

def sampler(pair,grade,area,price,weights,control):
    target,cells,total=pair
    groups={}
    options=[]
    class Limit(Exception):pass
    def register(pool):
        if pool in groups:return groups[pool]
        # Collapse all non-target items into one zero contribution, and
        # combine equal-price alternatives while retaining their relative odds.
        by={}
        for i in pool:
            key=(int(area[i]),int(price[i])) if grade[i]==target else (0,0)
            by.setdefault(key,[]).append(i)
        choices=[]
        for (a,v),ids in sorted(by.items()):
            cdf=weights[ids].cumsum()
            choices.append((a,v,float(cdf[-1]),np.array(ids),cdf/cdf[-1]))
        scale=sum(x[2] for x in choices)
        index=len(options)
        options.append(tuple((a,v,p/scale,ids,cdf) for a,v,p,ids,cdf in choices))
        groups[pool]=index
        return index

    visits=0
    @lru_cache(maxsize=30000)
    def suffix(keys,left,budget):
        nonlocal visits
        visits+=1
        if visits%128==0:
            if control:control.check()
            if visits>24000:raise Limit
        if not keys:return float(left==budget==0),()
        if left<0 or budget<0 or (left==0)!=(budget==0):return 0.,()
        branches=[];mass=0.
        for a,v,p,ids,cdf in options[keys[0]]:
            if a>left or v>budget:continue
            rest,_=suffix(keys[1:],left-a,budget-v)
            if rest<=0:continue
            mass+=p*rest
            branches.append((mass,a,v,ids,cdf))
        return mass,tuple(branches)

    def draw(slots,rng,n):
        if visits>24000:return NotImplemented
        order=[(register(pool),j) for j,pool in enumerate(slots)]
        # Process forced grade slots first. Reuse the same suffix across
        # permutations of a layout, then restore the original slot ordering.
        order.sort(key=lambda t:(options[t[0]][0][0]==0,len(options[t[0]]),t[0]))
        keys=tuple(i for i,_ in order)
        try:prob,_=suffix(keys,cells,total)
        except Limit:return NotImplemented
        if not prob:return None
        picks=np.empty((len(slots),n),int)
        states={(cells,total):np.arange(n)}
        for depth,(_,pos) in enumerate(order):
            nxt={}
            rest=keys[depth:]
            for (a,v),idx in states.items():
                weight,branches=suffix(rest,a,v)
                if len(branches)>1:
                    labels=np.searchsorted([b[0] for b in branches],rng.random(len(idx))*weight)
                for k,(_,da,dv,ids,cdf) in enumerate(branches):
                    sel=idx if len(branches)==1 else idx[labels==k]
                    if not len(sel):continue
                    picks[pos,sel]=ids[0] if len(ids)==1 else ids[np.searchsorted(cdf,rng.random(len(sel)))]
                    nxt.setdefault((a-da,v-dv),[]).append(sel)
            states={k:(v[0] if len(v)==1 else np.concatenate(v)) for k,v in nxt.items()}
        return picks,np.full(n,prob)
    return draw
