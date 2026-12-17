"""Match two disjoint price clues separately, preserving the product prior per slot."""
from fractions import Fraction
from math import ceil,floor
import numpy as np
from auction.solver.trials import PRICE,AREA,catalog_mask,compatible_trials,stratified

def branches(facts,capacity):
    """Arithmetic support on the 50-coin grid including both rounding ties."""
    limits={}
    for key,lo,hi in facts:
        a,b=limits.get(key,(0,float('inf')))
        limits[key]=(max(lo,a),min(hi,b))
    result={}
    for key,(lo,hi) in limits.items():
        scope,kind=key.split('/')
        if lo!=hi or lo<=0 or kind not in ('单件均价','每格均价'):continue
        units='件数' if kind=='单件均价' else '占格'
        a,b=limits.get(scope+'/'+units,(1,capacity))
        low,high=limits.get(scope+'/总价',(0,float('inf')))
        opts=[]
        for n in range(max(1,ceil(a)),floor(min(capacity,b))+1):
            v=50*round(lo*n/50)
            if low<=v<=high and abs(v-lo*n)<=.005*n+1e-7:opts.append((n,v))
        result[key]=tuple(opts)
    return result


def size_counts(domains, capacity):
    """Necessary counts for groups whose membership depends only on area."""
    allowed = {}
    for key, pairs in domains.items():
        scope, kind = key.split('/')
        if not scope.endswith('格') or not scope[:-1].isdigit():
            continue
        size = int(scope[:-1])
        if size == 0:
            continue
        units = size if kind == '每格均价' else 1
        counts = {n // units for n, _ in pairs
                  if n % units == 0 and n // units * size <= capacity}
        if size in allowed:
            counts &= allowed[size]
        allowed[size] = counts
    return allowed


def narrow_domains(domains,pools,hidden,area,control):
    """Required slots contribute one of their own prices. Optional slots may
    reuse any possible price. This relaxation only deletes impossible sums.
    """
    result={}
    for key,pairs in domains.items():
        scope,kind=key.split('/')
        mask=catalog_mask(scope)
        if mask is None or not pairs:
            result[key]=pairs
            continue
        forced=[];optional=set()
        outside=0;possible=0
        for g in pools:
            hits=[i for i in g if mask[i]]
            if len(hits)==len(g):forced.append(g)
            else:optional.update(hits)
            if hits:possible+=1
            else:outside+=min(int(AREA[i]) for i in g)
        free=[i for i in hidden if mask[i]]
        optional.update(free)
        low=len(forced)
        high=int(area)-outside
        if kind=='每格均价':
            low=sum(min(int(AREA[i]) for i in g) for g in forced)
        elif not free:high=min(high,possible)
        pairs=tuple((n,v) for n,v in pairs if low<=n<=high)
        result[key]=pairs
        if kind!='单件均价':continue
        targets={n:v//50 for n,v in pairs if n<=20 and v<=5_000_000}
        if not targets:continue
        cap=(1<<(max(targets.values())+1))-1
        bits=1
        extra={int(PRICE[i]//50) for i in optional}
        for j in range(max(targets)):
            if control:control.check()
            prices={int(PRICE[i]//50) for i in forced[j]} if j<len(forced) else extra
            shifted=0
            for price in prices:shifted|=bits<<price
            bits=shifted&cap
            if j+1 in targets and not (bits>>targets[j+1])&1:
                result[key]=tuple(pair for pair in result[key] if pair[0]!=j+1)
    return result

def resolved(facts,domains):
    known={(k,lo) for k,lo,hi in facts if lo==hi}
    add=[]
    for key,pairs in domains.items():
        if len(pairs)!=1:continue
        scope,kind=key.split('/')
        n,total=pairs[0]
        for suffix,val in (('件数' if kind=='单件均价' else '占格',n),('总价',total)):
            name=scope+'/'+suffix
            if (name,val) not in known:
                add.append((name,val,val))
                known.add((name,val))
    return (*facts,*add)

def describe(domains):
    lines=[]
    for key,pairs in domains.items():
        scope,kind=key.split('/')
        unit='件' if kind=='单件均价' else '格'
        opts='、'.join(f'{n}{unit} {v:,}' for n,v in pairs[:3])
        if len(pairs)>3:opts+=' 等'
        if opts:lines.append(f'均价推算  {scope}候选小计  {opts}')
    return tuple(lines)

def make_sampler(facts,weights,capacity,visible,domains=None,*,project_only=False):
    if domains is None:domains=branches(facts,capacity)
    if len(domains)!=2:return None
    params=[]
    for key,pairs in domains.items():
        scope,kind=key.split('/')
        mask=catalog_mask(scope)
        ratios={Fraction(v//50,n) for n,v in pairs}
        if mask is None or len(ratios)!=1:return None
        ratio=ratios.pop()
        units=AREA if kind=='每格均价' else np.ones_like(AREA)
        params.append((mask,units,ratio,{n for n,v in pairs}))
    if (params[0][0]&params[1][0]).any():return None
    # Extra stringent equalities are cheaper to handle by a full joint join.
    scopes={key.split('/')[0] for key in domains}
    extra=[k for k,a,b in facts if a==b and k.split('/')[0] not in scopes
           and k.split('/')[1] in ('占格','件数','总价') and k!='全部/占格']
    if not project_only and (len(extra)>1 or any(k.endswith('/总价') for k in extra)):return None
    return SplitSampler(params,facts,weights,visible)

class SplitSampler:
    def __init__(self,params,facts,weights,visible):
        self.params=params
        self.facts=facts
        self.visible=visible
        self.weights=weights
        self.cache={}
        self.scores=[]
        for mask,units,ratio,opts in params:
            key=(PRICE//50)*ratio.denominator-units*ratio.numerator
            self.scores.append((np.r_[key,0],np.r_[units,0],np.isin(np.arange(145),list(opts))))

    def slot(self,g):
        if g in self.cache:return self.cache[g]
        ids=np.asarray(g)
        w=self.weights[ids]
        if not w.sum()>0:return None
        w=w/w.sum()
        a,b=[v[0][ids] for v in self.params]
        other=~(a|b)
        p,q,r=[float(w[sel].sum()) for sel in (a,b,other)]
        def table(mask):
            ids2=ids[mask]
            cdf=np.cumsum(w[mask])
            if not len(ids2) or cdf[-1]<=0:return None
            cdf/=cdf[-1]
            return ids2,cdf
        # Each projected slot can be absent (-1). Its probability is exactly
        # the sum of its alternatives in the original catalog distribution.
        def projected(mask,prob):
            if not prob:return None
            members=ids[mask]
            cdf=np.cumsum(w[mask])
            if np.any(w[~mask]>0):
                return np.r_[members,-1],np.r_[cdf,1.]
            cdf[-1]=1.
            return members,cdf
        # A-only, B-only and neither occur with proposal probabilities
        # p(1-q), q(1-p), (1-p)(1-q). Correct to p,q,r respectively.
        corr=(1.,1.,1.) if not (p and q) else (1/(p+r),1/(q+r),r/((p+r)*(q+r)))
        self.cache[g]=(projected(a,p),projected(b,q),table(other),corr)
        return self.cache[g]

    def match(self,tables,side,rng,draws,take):
        score,units,legal=self.scores[side]
        active=[i for i,t in enumerate(tables) if t[side] is not None]
        if not active:return None
        # Drop impossible denominators before drawing either half.
        lo=hi=0
        for i in active:
            u=units[tables[i][side][0]]
            lo+=int(u.min());hi+=int(u.max())
        if not legal[lo:hi+1].any():return None
        order=rng.permutation(active)
        halves=[]
        for indices in (order[::2],order[1::2]):
            ids=np.empty((len(indices),draws),np.int16)
            for j,i in enumerate(indices):
                members,cdf=tables[i][side]
                ids[j]=members[0] if len(members)==1 else members[cdf.searchsorted(rng.random(draws),side='right')]
            halves.append((indices,ids,score[ids].sum(0)))
        left,right=halves
        # Empty groups have zero deviation too, but cannot explain a
        # positive average. Place empty right draws last in their bucket.
        nonempty=(right[1]>=0).any(0)
        if nonempty.all():order=right[2].argsort()
        else:
            seq=np.r_[np.flatnonzero(nonempty),np.flatnonzero(~nonempty)]
            order=seq[right[2][seq].argsort(kind='stable')]
        lookup=right[2][order]
        query=-left[2]
        starts=lookup.searchsorted(query)
        ends=lookup.searchsorted(query,side='right')
        if not nonempty.all():
            pop=np.r_[0,np.cumsum(nonempty[order])]
            ends=np.where((left[1]>=0).any(0),ends,starts+pop[ends]-pop[starts])
        sums=np.cumsum(ends-starts)
        count=int(sums[-1])
        if not count:return None
        offsets=(stratified(rng,take)*count).astype(int)
        x=sums.searchsorted(offsets,side='right')
        y=order[ends[x]+offsets-sums[x]]
        picked=np.full((len(tables),take),-1,np.int16)
        picked[left[0]]=left[1][:,x]
        picked[right[0]]=right[1][:,y]
        valid=legal[units[picked].sum(0)]
        return picked,valid,count/(draws*draws)

    def draw(self,slots,rng,limit,draws=2048,take=192):
        tables=[self.slot(g) for g in slots]
        if any(t is None for t in tables):return NotImplemented
        first=self.match(tables,0,rng,draws,take)
        if first is None:return None
        second=self.match(tables,1,rng,draws,take)
        if second is None:return None
        a,va,ma=first;b,vb,mb=second
        picks,mass=combine(tables,a,b,rng,va&vb)
        if not len(mass):return None
        mass*=ma*mb
        mass[~compatible_trials(picks,self.facts,self.visible)]=0
        cdf=mass.cumsum()
        if cdf[-1]<=0:return None
        # Keep the rejected draws in the denominator. If only a few pairs
        # survive, don't multiply them to create artificial effective samples.
        if len(mass)<=limit:return picks,mass*(limit/take)
        if np.count_nonzero(mass)<=limit:
            keep=mass>0
            return picks[:,keep],mass[keep]*(limit/take)
        selected=cdf.searchsorted(stratified(rng,limit)*cdf[-1],side='right')
        return picks[:,selected],np.full(limit,cdf[-1]/take)


def combine(tables,a,b,rng,eligible=True):
    valid=eligible & ~((a>=0)&(b>=0)).any(0)
    a=a[:,valid];b=b[:,valid]
    picks=np.maximum(a,b)
    mass=np.ones(picks.shape[1])
    for j,(_,_,other,(ca,cb,co)) in enumerate(tables):
        if ca!=1. or cb!=1.:
            mass*=np.where(a[j]>=0,ca,np.where(b[j]>=0,cb,co))
        missing=picks[j]<0
        if missing.any():
            if other is None:
                mass[missing]=0
                picks[j,missing]=0
            else:
                ids,cdf=other
                picks[j,missing]=ids[cdf.searchsorted(rng.random(missing.sum()),side='right')]
    return picks,mass
