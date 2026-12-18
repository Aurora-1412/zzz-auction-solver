"""Conditional catalog draws for the displayed forecast's hit probability."""
from functools import lru_cache
from fractions import Fraction
from itertools import combinations,combinations_with_replacement
from random import Random

import numpy as np
from math import comb,gcd

from auction.solver.space import DEFAULT_EMPTY_CELLS,ITEMS,bottom_empty_weight,row_mask,prefix_minimum,prefix_capacity
from auction.clues.rules import CATEGORIES, GRADES
from auction.solver.rooms import red_count_weight
from auction.solver.fixed_grade import fixed_pair,sampler


PRICE=np.array([i['price'] for i in ITEMS])
AREA=np.array([i['w']*i['h'] for i in ITEMS])
GRADE=np.array([GRADES.index(i['q']) for i in ITEMS])
CATEGORY=np.array([CATEGORIES.index(i['cat']) for i in ITEMS])


@lru_cache(maxsize=64)
def catalog_mask(scope):
    if scope=='全部':return np.ones(len(ITEMS),bool)
    if scope=='金红':return GRADE>=3
    if scope in tuple(GRADES):return GRADE==GRADES.index(scope)
    if scope in CATEGORIES:return CATEGORY==CATEGORIES.index(scope)
    if scope.endswith('格') and scope[:-1].isdigit():return AREA==int(scope[:-1])
    return None


@lru_cache(maxsize=128)
def receipt_candidates(facts):
    """Eliminate catalog IDs that cannot occur in a small, exactly priced group."""
    known={key:v for key,v,hi in facts if v==hi}
    allowed=np.ones(len(ITEMS),bool)
    for key,total in known.items():
        scope,kind=key.split('/')
        if kind!='总价' or scope+'/件数' not in known:continue
        n=int(known[scope+'/件数'])
        if not 1<=n<=4:continue
        mask=catalog_mask(scope)
        if mask is None:continue
        area=known.get(scope+'/占格')
        eligible=mask&(PRICE<=total)
        if area is not None:eligible &= AREA<=area+1-n
        ids=np.flatnonzero(eligible)
        if comb(len(ids)+n-1,n)>60000:continue
        possible=set()
        for group in combinations_with_replacement(ids,n):
            if sum(PRICE[i] for i in group)==total and (area is None or sum(AREA[i] for i in group)==area):
                possible.update(group)
        keep=~mask
        keep[list(possible)]=True
        allowed &= keep
    return tuple(allowed)


def compatible_trials(picks,facts,visible):
    """Check every simulated warehouse, including the items beyond the visible slots."""
    grades=GRADE[picks];prices=PRICE[picks];areas=AREA[picks]
    valid=np.ones(picks.shape[1],bool)
    for key,lo,hi in facts:
        scope,kind=key.split('/')
        eligible=catalog_mask(scope)
        if eligible is None:return np.zeros_like(valid)
        mask=eligible[picks]
        if kind=='隐藏件数':value=mask[visible:].sum(axis=0)
        elif kind=='件数':value=mask.sum(axis=0)
        elif kind in ('占格','轮廓占格'):value=(areas*mask).sum(axis=0)
        elif kind=='总价':value=(prices*mask).sum(axis=0)
        elif kind in ('单件均价','每格均价'):
            units=mask.sum(axis=0) if kind=='单件均价' else (mask*areas).sum(axis=0)
            value=(mask*prices).sum(axis=0)/np.maximum(1,units)
            lo-=.005;hi+=.005
        elif kind=='占格最多单件占格':value=np.where(mask,areas,0).max(axis=0)
        elif kind=='最高品质':value=np.where(mask,grades,-1).max(axis=0)
        elif kind in ('最高品质单件占格','最高品质单价','占格最多单价'):
            rank=areas if kind=='占格最多单价' else grades
            field=areas if kind=='最高品质单件占格' else prices
            top=np.where(mask,rank,-1).max(axis=0)
            valid &= (mask & (rank==top) & (field>=lo) & (field<=hi)).any(axis=0)
            continue
        else:return np.zeros_like(valid)
        valid &= (value>=lo)&(value<=hi)
    return valid


@lru_cache(maxsize=4096)
def shape_groups(pool):
    groups={}
    for i in pool:
        a=ITEMS[i]
        groups.setdefault((a['w'],a['h']),[]).append(i)
    return tuple((shape,tuple(group)) for shape,group in groups.items())


@lru_cache(maxsize=32768)
def rectangle(x,y,w,h):
    return sum(((1<<w)-1)<<(12*j+x) for j in range(y,y+h))


def fitting_mass(pool, weights):
    """Prior mass at the next free cell, before excluding exhausted grades."""
    shapes = [(w, h, float(weights[list(g)].sum())) for (w,h),g in shape_groups(pool)]

    @lru_cache(maxsize=8192)
    def total(free):
        y,x = divmod((free & -free).bit_length()-1,12)
        return sum(m for w,h,m in shapes if x+w <= 12
                   and not rectangle(x,y,w,h) & ~free)
    return total


def proposal_scale(pool, weights, total):
    """Tilt toward larger footprints when many grades have been ruled out.

    Choose a per-cell factor so the tilted pool has the original mass on an
    open board. Correct the actual proposal at every placement, including
    boundaries and holes where fewer sizes fit.
    """
    mass = np.bincount(AREA[list(pool)],weights=weights[list(pool)])
    if not mass.sum() or mass.sum()>=total:
        return None
    low,high = 1.,total/mass.sum()
    for _ in range(32):
        mid = (low+high)/2
        if np.polynomial.polynomial.polyval(mid,mass)<total:
            low = mid
        else:
            high = mid
    return tuple(high**i for i in range(len(mass)))


def fixed_count_draws(shapes):
    """Propose a complete sequence at a fixed item count, then correct its law.

    A draw uses one size tilt throughout. Zero is the unchanged placement
    prior. The other tilts cover denser/sparser boards. For an accepted path
    the sum of areas is known, so only local normalizers vary by path.
    """
    from bisect import bisect
    from itertools import accumulate
    from math import exp, prod

    slopes = (0., -.16, .16, -.4, .4)
    options = [(w, rectangle(0,0,w,h), group, float(mass), w*h)
               for w,h,group,mass in shapes if mass>0]
    if not options:
        return lambda *args: 0.
    width = max(t[0] for t in options)
    largest = max(t[4] for t in options)
    window = 0
    for _,mask,_,_,_ in options:
        window |= mask

    @lru_cache(maxsize=4096)
    def choices(columns, local):
        # Only cells in the footprint of at least one shape can affect a fit.
        fits = [(mask,group,mass,area) for w,mask,group,mass,area in options
                if w<=columns and local&mask==mask]
        if not fits:
            return None
        cdfs = [tuple(accumulate(m*exp(beta*a) for _,_,m,a in fits)) for beta in slopes]
        total = cdfs[0][-1]
        return fits,cdfs,tuple(total/cdf[-1] for cdf in cdfs),total

    def draw(free, count, rng, slots, positions, prior_mass=None):
        initial = area = free.bit_count()
        if not count:
            return float(not free)
        if not count<=area<=count*largest:
            return 0.
        branch = rng.randrange(len(slopes))
        norms = []
        checks = []
        for left in range(count-1,-1,-1):
            pos = (free & -free).bit_length()-1
            entry = choices(min(width,12-pos%12), (free>>pos)&window)
            if entry is None:
                return 0.
            fits,cdfs,ratios,total = entry
            cdf = cdfs[branch]
            mask,group,_,size = fits[bisect(cdf,rng.random()*cdf[-1],0,len(fits)-1)]
            area -= size
            if not left<=area<=left*largest:
                return 0.
            if prior_mass:
                checks.append((total,free))
            norms.append(ratios)
            slots.append(group)
            positions.append(pos)
            free ^= mask<<pos
        # q_mix / p = mean_beta exp(beta * original_area) * product(Z0 / Zbeta).
        # Do not retry on the same board until success. Failure probability
        # is part of the evidence for its area and visible anchors.
        evidence = prod(total/prior_mass(mask) for total,mask in checks)
        ratio = sum(exp(beta*initial)*prod(column)
                    for beta,column in zip(slopes,zip(*norms)))
        return evidence*len(slopes)/ratio
    return draw


def outside_cells(widths):
    """Physical cells outside the current candidate area, in the same 12-column grid."""
    return sum((4095^((1<<int(w))-1))<<(12*y) for y,w in enumerate(() if widths is None else widths))


def counted_layouts(anchors,pools,hidden_pool,facts,rows,missing,area_limits,control=None,domain=None,history=()):
    """Enumerate completions of a nearly located lot, including unmarked pieces."""
    floors,widths=domain or ((),())
    required=sum(((1<<w)-1)<<(12*y) for y,w in enumerate(floors))
    blocked=outside_cells(widths)
    fixed=0
    for x,y,w,h in anchors:
        w,h=w or 1,h or 1
        if x<1 or y<1 or x+w>13 or y+h>rows+1:return {}
        rect=rectangle(x-1,y-1,w,h)
        if (fixed|blocked)&rect:return {}
        fixed|=rect
    shape_pools=[dict(shape_groups(p)) for p in pools]
    hidden_shapes=dict(shape_groups(hidden_pool))
    selected=[(w,h) for _,_,w,h in anchors]
    free_options={}
    for i,(x,y,w,h) in enumerate(anchors):
        if w:continue
        bit=rectangle(x-1,y-1,1,1)
        options=[]
        for w,h in shape_pools[i]:
            for col in range(max(0,x-w),min(x,13-w)):
                for row in range(max(0,y-h),min(y,rows+1-h)):
                    extra=rectangle(col,row,w,h)^bit
                    if not (fixed|blocked)&extra:options.append((i,(w,h),extra))
        free_options[i]=options
    hidden=[(-1,(w,h),r) for w,h in hidden_shapes for x in range(13-w) for y in range(rows+1-h)
            if not (r:=rectangle(x,y,w,h))&(fixed|blocked)] if missing else []
    # A rounded average for (say) two-cell items admits only specific
    # integer denominators on the catalog price grid.
    size_limits=[]
    for key,lo,hi in facts:
        scope,kind=key.split('/')
        if not scope.endswith('格') or not scope[:-1].isdigit():continue
        area=int(scope[:-1])
        if kind=='单件均价' and lo==hi:
            sizes={n for n in range(1,len(anchors)+missing+1)
                   if abs(round(lo*n/50)*50-lo*n)<=.005*n+1e-7}
        elif kind=='件数':sizes=set(range(int(np.ceil(lo)),int(hi)+1))
        else:continue
        size_limits.append((area,sizes))
    def gaps(mask):
        return ((1<<mask.bit_length())-1)^mask
    layouts={};visits=0
    def budget():
        nonlocal visits
        visits+=1
        if control and not visits%128:control.check()
        if visits>150000:raise OverflowError
    def save(mask,extras):
        if required & ~mask or not area_limits[0]<=mask.bit_count()<=area_limits[1]:return
        shapes=(*selected,*sorted(extras))
        if any(sum(w*h==area for w,h in shapes) not in sizes for area,sizes in size_limits):return
        layouts[shapes]=layouts.get(shapes,0)+bottom_empty_weight(mask,history)
    def place(mask,remaining,extras):
        budget()
        if mask.bit_count()>area_limits[1]:return
        available={i:[p for p in free_options[i] if not mask&p[2]] for i in remaining}
        best=min(available.values(),key=len) if available else None
        if best==[]:return
        count=missing-len(extras)
        unseen=[p for p in hidden if not mask&p[2]] if count else []
        if len(unseen)<count:return
        needed=gaps(mask)
        if best is None and not needed:
            if not count:save(mask,extras)
            else:
                for group in combinations(unseen,count):
                    budget()
                    filled=mask
                    for _,shape,rect in group:
                        if filled&rect:break
                        filled|=rect
                    else:
                        if not gaps(filled):save(filled,extras+[p[1] for p in group])
            return
        while needed:
            bit=needed&-needed
            hits=[p for opts in available.values() for p in opts if p[2]&bit]
            hits.extend(p for p in unseen if p[2]&bit)
            if not hits:return
            if best is None or len(hits)<len(best):best=hits
            needed^=bit
        for i,shape,rect in best:
            if i<0:place(mask|rect,remaining,extras+[shape])
            else:
                selected[i]=shape
                place(mask|rect,remaining-{i},extras)
    try:place(fixed,set(free_options),[])
    except OverflowError:return None
    return layouts


def condition_prices(picks,slots,clues,options,item_weights,rng):
    """Draw the last unknown price of a subtotal conditionally, retaining its prior mass."""
    mass=np.ones(picks.shape[1])
    used=np.zeros(len(ITEMS),bool)
    for scope,kind,target in clues:
        eligible=catalog_mask(scope)
        if eligible is None or np.any(used & eligible):continue
        candidates=[(len(options[g]),i) for i,g in enumerate(slots)
                    if len(options[g])>1 and eligible[list(g)].all()]
        if not candidates:continue
        _,i=max(candidates)
        group=slots[i]
        mask=eligible[picks]
        subtotal=(PRICE[picks]*mask).sum(axis=0)-PRICE[picks[i]]
        units=1 if kind=='总价' else mask.sum(axis=0) if kind=='单件均价' else (AREA[picks]*mask).sum(axis=0)
        # Catalog prices are multiples of 50. Rounding a displayed average
        # to two decimals changes the reconstructed total by less than one tick.
        required=(np.rint((target*units-subtotal)/50)*50).astype(int)
        group_mass=item_weights[list(group)].sum()
        for price in np.unique(required):
            columns=required==price
            items=options[group].get(price)
            if not items:
                mass[columns]=0
                continue
            weights=item_weights[items]
            mass[columns]*=weights.sum()/group_mass
            picks[i,columns]=rng.choice(items,int(columns.sum()),p=weights/weights.sum())
        used|=eligible
    return mass


def exact_features(facts,capacity):
    """Integer contributions which can be matched exactly between two halves of a lot."""
    features=[];targets=[]
    for key,lo,hi in facts:
        if lo!=hi:continue
        scope,kind=key.split('/')
        mask=catalog_mask(scope)
        if mask is None:continue
        if kind in ('单件均价','每格均价'):
            # Determine the fraction in catalog ticks only if every compatible
            # denominator gives the same ratio after the game's two-decimal rounding.
            ratios=set()
            for n in range(1,capacity+1):
                ticks=round(n*lo/50)
                if abs(ticks*50/n-lo)<=.00500001:ratios.add(Fraction(ticks,n))
            if len(ratios)!=1:continue
            ratio=ratios.pop()
            units=AREA if kind=='每格均价' else 1
            contribution=(PRICE//50)*ratio.denominator-units*ratio.numerator
            target=0
        elif kind in ('总价','占格','件数') and int(lo)==lo:
            contribution={'总价':PRICE,'占格':AREA,'件数':1}[kind]
            target=int(lo)
        else:continue
        features.append(np.asarray(mask*contribution,dtype=np.int64))
        targets.append(target)
    return np.array(features,dtype=np.int64).reshape(-1,len(ITEMS)),np.asarray(targets,dtype=np.int64)


def stratified(rng,n):
    # Independent permutations per slot keep each row a product draw.
    return (rng.permutation(n)+rng.random(n))/n


def matched_picks(slots,cdfs,features,targets,rng,draws,limit,required=None,cache=None):
    """Join on clue contributions only. Resolve interchangeable items afterwards."""
    if cache is None:cache={}
    if not len(targets) and required is None:
        return _join_picks(slots,cdfs,features,targets,rng,draws,limit)
    active=[];free=[];residual=targets.copy()
    need=required
    for i,g in enumerate(slots):
        if g not in cache:
            ids,cdf=cdfs[g]
            bins={}
            for j in ids:
                key=(features[:,j].tobytes(),required is not None and bool(required[j]))
                bins.setdefault(key,[]).append(int(j))
            alternatives=None
            reps=ids
            if 1<len(bins)<len(ids):
                weights=dict(zip(ids,np.diff(np.r_[0.,cdf])))
                flat=[];bounds=[];totals=[];heads=[]
                offsets=np.zeros(len(ITEMS),int)
                for members in bins.values():
                    sub=np.cumsum([weights[j] for j in members])
                    if sub[-1]<=0:continue
                    heads.append(members[0])
                    offsets[members[0]]=len(totals)
                    flat.extend(members)
                    bounds.extend(len(totals)+sub/sub[-1])
                    totals.append(sub[-1])
                alternatives=(offsets,np.asarray(flat),np.asarray(bounds))
                reps=np.asarray(heads);cdf=np.cumsum(totals);cdf/=cdf[-1]
            cache[g]=(len(bins)==1,alternatives,reps,cdf)
        fixed=cache[g][0]
        if fixed:
            residual-=features[:,g[0]]
            if need is not None and need[g[0]]:need=None
            free.append(i)
        else:active.append(i)
    if not active:
        if residual.any() or need is not None:return None
        mass=np.ones(limit)
    else:
        pair=_join_picks([slots[i] for i in active],cdfs,features,residual,rng,draws,limit,need,cache)
        if pair is None:return None
        chosen,mass=pair
    picks=np.empty((len(slots),limit),int)
    for i in free:
        ids,cdf=cdfs[slots[i]]
        picks[i]=ids[0] if len(ids)==1 else ids[cdf.searchsorted(stratified(rng,limit))]
    for i,row in zip(active,chosen if active else ()):
        picks[i]=row
        # A rare compatible pair can be reused many times. Its full identity
        # must not be duplicated if the join only needed a grade or area.
        alternatives=cache[slots[i]][1]
        if alternatives:
            offsets,ids,cdf=alternatives
            picks[i]=ids[cdf.searchsorted(offsets[row]+stratified(rng,limit),side='right')]
    return picks,mass


def _join_picks(slots,cdfs,features,targets,rng,draws,limit,required=None,cache=None):
    """Join independent catalog draws on additive clues without rejecting two entire lots."""
    if not len(targets) and required is None:
        picks=np.empty((len(slots),limit),int)
        for i,group in enumerate(slots):
            ids,cdf=cdfs[group]
            picks[i]=ids[cdf.searchsorted(rng.random(limit))] if len(ids)>1 else ids[0]
        return picks,np.ones(limit)
    # Mix large/small and visible/hidden slots across the two halves.
    order=rng.permutation(len(slots))
    sides=[];scores=[]
    for subset in (order[::2],order[1::2]):
        samples=np.empty((len(subset),draws),int)
        score=np.zeros((len(targets),draws),np.int64)
        constant=np.zeros(len(targets),np.int64)
        for j,i in enumerate(subset):
            group=slots[i]
            _,_,ids,cdf=cache[group]
            if len(ids)==1:
                samples[j].fill(ids[0])
                constant+=features[:,ids[0]]
            else:
                samples[j]=ids[cdf.searchsorted(rng.random(draws))]
                score+=np.take(features,samples[j],axis=1)
        score+=constant[:,None]
        sides.append(samples)
        scores.append(score)
    left,right=scores
    varying=np.any(left!=left[:,:1],axis=1)|np.any(right!=right[:,:1],axis=1)
    if np.any((left[:,0]+right[:,0]!=targets)&~varying):return None
    if varying.any() or required is not None:
        # Lexicographic byte order is sufficient for equality joins, including signed keys.
        def keys(matrix):
            if not matrix.shape[0]:return np.zeros(draws,dtype=int)
            if matrix.shape[0]==1:return matrix[0]
            packed=np.ascontiguousarray(matrix.T)
            return packed.view(np.dtype((np.void,packed.shape[1]*packed.itemsize))).ravel()
        query=keys((targets[:,None]-left)[varying])
        lookup=keys(right[varying])
        if required is None:
            order_right=lookup.argsort()
        else:
            # A zero denominator satisfies the linearized average equation.
            # Place nonempty right halves first within each score bucket.
            populated=required[sides[1]].any(axis=0)
            by_presence=np.concatenate((np.flatnonzero(populated),np.flatnonzero(~populated)))
            order_right=by_presence[lookup[by_presence].argsort(kind="stable")]
        sorted_keys=lookup[order_right]
        first=np.searchsorted(sorted_keys,query)
        counts=np.searchsorted(sorted_keys,query,side='right')-first
        if required is not None:
            prefix=np.r_[0,np.cumsum(populated[order_right])]
            counts=np.where(required[sides[0]].any(axis=0),counts,prefix[first+counts]-prefix[first])
        cumulative=np.cumsum(counts)
        matches=int(cumulative[-1])
        if not matches:return None
        # Each compatible pair has equal prior sampling mass. Subsample pairs
        # uniformly and retain their full multiplicity when combining layouts.
        offsets=(stratified(rng,limit)*matches).astype(np.int64)
        a=cumulative.searchsorted(offsets,side='right')
        b=order_right[first[a]+offsets-(cumulative[a]-counts[a])]
    else:
        matches=draws**2
        a,b=rng.integers(draws,size=(2,limit))
    picks=np.empty((len(slots),limit),int)
    picks[order[::2]]=sides[0][:,a]
    picks[order[1::2]]=sides[1][:,b]
    return picks,np.full(limit,matches/draws**2)


class SubtotalSampler:
    """Draw catalog items conditional on the reported prices, including unknown membership."""
    def __init__(self,clues,facts,item_weights,direct=False,enumerated=False,control=None):
        self.control=control
        # Each price draw narrows every slot to IDs with identical contributions.
        # This also preserves earlier subtotals when price scopes overlap.
        self.clues=sorted(clues,key=lambda c:c[0].endswith('格'))
        totals={scope for scope,kind,_ in self.clues if kind=='总价'}
        self.clues=[c for c in self.clues if c[1]=='总价' or c[0] not in totals]
        structural={k.split('/')[0] for k,_,_ in facts if k.split('/')[1] in ('件数','占格','隐藏件数')}
        if direct:
            known={k:v for k,v,hi in facts if v==hi}
            targets=[]
            for scope in sorted(structural):
                n=known.get(scope+'/件数')
                area=known.get(scope+'/占格')
                if n is None and area is None or scope=='全部':continue
                targets.append((scope,'件数占格',(n,area)))
            self.clues=targets+self.clues
            structural=set()
        flags=[catalog_mask(scope) for scope in sorted(structural) if scope!='全部' and catalog_mask(scope) is not None]
        self.signatures=[tuple(bool(flag[i]) for flag in flags) for i in range(len(ITEMS))]
        self.weights=item_weights
        self.dense_limit=650000 if enumerated else 45000
        self.groups={}
        self.options={}
        self.plan=lru_cache(maxsize=16 if enumerated else 96)(self._plan)

    def register(self,pool):
        if pool in self.groups:return
        grouped={}
        for i in pool:
            grouped.setdefault(self.signatures[i],[]).append(i)
        self.groups[pool]={i:tuple(g) for g in grouped.values() for i in g}

    def choices(self,group,scope,kind):
        key=group,scope,kind
        if key not in self.options:
            mask=catalog_mask(scope)
            parts={}
            for i in group:
                if kind in ('计件','计格','计件计格'):
                    units=int(mask[i] and kind=='计件计格')
                    amount=int(mask[i])*(1 if kind=='计件' else int(AREA[i]))
                else:
                    amount=int(PRICE[i]//50) if mask[i] else 0
                    units=(int(AREA[i]) if kind=='每格均价' else 1) if mask[i] and kind!='总价' else 0
                parts.setdefault((units,amount),[]).append(i)
            norm=self.weights[list(group)].sum()
            self.options[key]=tuple((u,p,self.weights[g].sum()/norm,tuple(g)) for (u,p),g in parts.items())
        return self.options[key]

    def _plan(self,scope,kind,groups,units,ticks):
        # A suffix bitset contains the reachable prices at each denominator.
        # It is exact on the catalog's 50-coin grid and has no board-history inputs.
        options=[]
        for g in groups:
            options.append([o for o in self.choices(g,scope,kind) if o[0]<=units and o[1]<=ticks])
        if not all(options):return None
        minimum=sum(min(o[1] for o in group) for group in options)
        minimum_units=sum(min(o[0] for o in group) for group in options)
        if minimum>ticks or minimum_units>units:return None
        ticks-=minimum
        units-=minimum_units
        normalized=[]
        stride=0
        for group in options:
            low=min(o[1] for o in group)
            base_units=min(o[0] for o in group)
            normalized.append([(u-base_units,p-low,w,g) for u,p,w,g in group if u-base_units<=units])
            for u,p,w,g in normalized[-1]:stride=gcd(stride,p)
        stride=max(1,stride)
        if ticks%stride:return None
        ticks//=stride
        choices=[[(u,p//stride,w,g) for u,p,w,g in group] for group in normalized]
        # Bound memory for large observed totals without changing which
        # combinations are allowed. Other proposal batches can still match them.
        if (units+1)*(ticks+1)*len(groups)>80_000_000:return None
        # On small ledgers compute the exact prior mass of each suffix. This
        # removes proposal-weight noise from count and footprint constraints.
        if (units+1)*(ticks+1)*len(groups)<=self.dense_limit:
            base=np.zeros((units+1,ticks+1));base[0,0]=1.
            suffix=[base]
            for group in reversed(choices):
                if self.control:self.control.check()
                prev=suffix[-1];nxt=np.zeros_like(prev)
                for u,p,w,_ in group:
                    if p<=ticks:nxt[u:,p:]+=w*prev[:units+1-u,:ticks+1-p]
                suffix.append(nxt)
            if not suffix[-1][units,ticks]:return None
            return choices,suffix,units,ticks,True
        limit=(1<<(ticks+1))-1
        suffix=[[1]+[0]*units]
        for group in reversed(choices):
            if self.control:self.control.check()
            prev=suffix[-1];nxt=[0]*(units+1)
            for u,p,_,_ in group:
                for n in range(u,units+1):
                    if prev[n-u]:nxt[n]|=(prev[n-u]<<p)&limit
            suffix.append(nxt)
        if not ((suffix[-1][units]>>ticks)&1):return None
        return choices,suffix,units,ticks,False

    def draw(self,picks,slots,rng):
        mass=np.ones(picks.shape[1])
        applicable=[self.groups[g] for g in slots]
        for col in range(picks.shape[1]):
            if self.control:self.control.check()
            pools=[g[i] for g,i in zip(applicable,picks[:,col])]
            for scope,kind,target in self.clues:
                # Enumerate the denominators compatible with the game's rounded
                # average. Divide by the proposal probability of the chosen one.
                if kind=='件数占格':
                    count,area=target
                    kind='计件' if area is None else '计格' if count is None else '计件计格'
                    n=int(count) if kind=='计件计格' else 0
                    ticks=int(area if area is not None else count)
                    options=[self.choices(g,scope,kind) for g in pools]
                else:
                    options=[self.choices(g,scope,kind) for g in pools]
                    low=sum(min(o[0] for o in group) for group in options)
                    high=sum(max(o[0] for o in group) for group in options)
                    denominators=[n for n in range(low,high+1) if kind=='总价' or
                                  (n or not target) and abs(50*round(target*n/50)-target*n)<=.005*n+1e-7]
                    if not denominators:
                        mass[col]=0
                        break
                    n=int(rng.choice(denominators))
                    ticks=round(target*(1 if kind=='总价' else n)/50)
                    if kind=='总价' and ticks*50!=target:
                        mass[col]=0
                        break
                    mass[col]*=len(denominators)
                # Visit constrained slots first. A canonical pool order reuses
                # plans across draws with the same footprints and grade counts.
                order=[]
                for i,opts in enumerate(options):
                    if len(opts)==1:
                        u,p,_,ids=opts[0]
                        n-=u;ticks-=p;pools[i]=ids
                    else:order.append(i)
                if min(n,ticks)<0 or not order and (n or ticks):
                    mass[col]=0
                    break
                if not order:continue
                order.sort(key=lambda i:(len(options[i]),pools[i]))
                plan=self.plan(scope,kind,tuple(pools[i] for i in order),n,ticks)
                if plan is None:
                    mass[col]=0
                    break
                choices,suffix,units,remaining,dense=plan
                if dense:mass[col]*=suffix[-1][units,remaining]
                for j,(i,choices_at_slot) in enumerate(zip(order,choices)):
                    tail=suffix[len(order)-j-1]
                    if dense:
                        feasible=[(u,p,w*tail[units-u,remaining-p],ids) for u,p,w,ids in choices_at_slot
                                  if u<=units and p<=remaining and tail[units-u,remaining-p]>0]
                    else:
                        feasible=[o for o in choices_at_slot if o[0]<=units and o[1]<=remaining and
                                  (tail[units-o[0]]>>(remaining-o[1]))&1]
                    total=sum(o[2] for o in feasible)
                    draw=rng.random()*total
                    for u,p,w,ids in feasible:
                        draw-=w
                        if draw<=0:break
                    pools[i]=ids
                    units-=u
                    remaining-=p
                    if not dense:mass[col]*=total
            if mass[col]:
                for i,g in enumerate(pools):
                    if len(g)==1:picks[i,col]=g[0]
                    else:
                        weights=self.weights[list(g)]
                        picks[i,col]=rng.choice(g,p=weights/weights.sum())
        return mass


def board_profiles(edges,area_limits,count,rng,widths=None,proposal=None):
    """Draw fresh left-packed row ends starting at this board's rightmost sightings."""
    edges=np.asarray(edges,dtype=int)
    caps=np.full_like(edges,12) if widths is None else np.asarray(widths,dtype=int)
    if caps.shape!=edges.shape or np.any(edges>caps):return np.empty((0,len(edges)),int)
    capacity=prefix_capacity(caps)
    lower=max(prefix_minimum(edges),int(np.ceil(area_limits[0])))
    upper=min(capacity,int(np.floor(area_limits[1])))
    if lower>upper:return np.empty((0,len(edges)),int)
    areas=np.arange(max(1,lower),upper+1)
    if not len(areas):return np.empty((0,len(edges)),int)
    # Keep sparser feasible boards in the prior, including those forced by clues.
    excess=np.maximum(0,capacity-areas-DEFAULT_EMPTY_CELLS)/12
    prior=1/(1+excess**2)
    prior/=prior.sum()
    proposal_mass=prior
    if proposal is not None:
        # For a limited number of remaining slots, favor smaller footprints.
        # Retain full support and correct every layout by p(area)/q(area).
        focused=np.exp(-(areas-lower)/3.)
        proposal_mass=.25*prior+.75*focused/focused.sum()
        proposal.update(zip(areas,prior/proposal_mass))
    targets=rng.choice(areas,count,p=proposal_mass)
    # Exactly one legal row profile per occupied area.
    return np.clip(targets[:,None]-12*np.arange(len(edges)),0,12)


def counted_price_trials(anchors,pools,hidden,facts,rows,missing,area_limits,weights,room_counts,*,domain=None,history=(),control=None,progress=None):
    """Integrate over complete placements, then draw identities conditional on disclosed prices."""
    layouts=counted_layouts(anchors,pools,hidden,facts,rows,missing,area_limits,control,domain,history)
    if not layouts:return None
    shapes=[dict(shape_groups(pool)) for pool in pools]+[dict(shape_groups(hidden))]*missing
    partial=[not a[2] for a in anchors]+[False]*missing
    @lru_cache(None)
    def group_mass(group):return weights[list(group)].sum()
    log_prior=[]
    choices=[]
    for layout,multiplicity in layouts.items():
        slots=tuple(groups[shape] for groups,shape in zip(shapes,layout))
        log_prior.append(np.log(multiplicity)+sum(np.log(group_mass(group)/(w*h if anchor else 1))
                         for group,(w,h),anchor in zip(slots,layout,partial)))
        choices.append(slots)
    prior=np.exp(np.asarray(log_prior)-max(log_prior))
    prior/=prior.sum()
    rng=np.random.default_rng(43997)
    prices=[(*key.split('/'),lo) for key,lo,hi in facts if lo==hi and key.split('/')[1] in ('总价','单件均价','每格均价')]
    solver=SubtotalSampler(prices,facts,weights,direct=True,enumerated=True,control=control)
    # A draw is independent even if it lands on the same arrangement as
    # another draw. Enumerating shapes removes layout search uncertainty.
    v=[];m=[]
    batch=16 if control else 512
    for _ in range(1536//batch):
        if control:control.check()
        for j,count in enumerate(rng.multinomial(batch,prior)):
            if not count:continue
            slots=choices[j]
            for g in slots:solver.register(g)
            picks=np.empty((len(slots),count),int)
            for i,g in enumerate(slots):
                # All IDs have the same initial signature in direct mode.
                picks[i]=g[0]
            mass=solver.draw(picks,slots,rng)
            valid=(mass>0)&compatible_trials(picks,facts,len(anchors))
            for grade,(lo,hi) in zip((3,4),room_counts):
                n=(GRADE[picks]==grade).sum(axis=0)
                valid&=(n>=lo)&(n<=hi)
            if valid.any():
                v.extend(PRICE[picks[:,valid]].sum(axis=0));m.extend(mass[valid])
        if progress and m:progress(np.asarray(v),np.asarray(m))
        if len(m)>=64 and sum(m)**2>=32*np.dot(m,m):break
    if not m:return None
    return np.asarray(v),np.asarray(m)


def joint_averages(facts):
    # Multiple exact averages rarely agree by chance in a small two-way join.
    return len({key for key,lo,hi in facts if lo==hi and lo>0 and
                key.split('/')[1] in ('每格均价','单件均价')})>=2


def hidden_choices(facts,groups,weights):
    """Condition hidden identities on complete reveals without changing shape odds."""
    excluded=[catalog_mask(k.split('/')[0]) for k,lo,hi in facts if k.endswith('/隐藏件数') and hi==0]
    if not excluded:return {}
    blocked=np.zeros(len(ITEMS),bool)
    for mask in excluded:
        if mask is not None:blocked |= mask
    result={}
    for _,_,group,total in groups:
        allowed=tuple(i for i in group if not blocked[i])
        if len(allowed)!=len(group):
            result[group]=(allowed,float(weights[list(allowed)].sum()/total) if allowed and total else 0.)
    return result


def partial_trials(anchors,pools,hidden_pool,facts,profiles,item_weights,room_counts,*,conditional=False,seed=43081,board_only=False,subtotals=False,control=None,on_first=None,adjust_red=False,domain=None,history=(),plans=None,trace=None):
    """Propose occupied row ends, complete the board and sample items within each footprint."""
    rng=np.random.default_rng(seed)
    geometry=Random(seed)
    rows=profiles.shape[1]
    fixed=0;edges=[0]*rows;unknown=[]
    for i,(x,y,w,h) in enumerate(anchors):
        x-=1;y-=1
        if min(x,y)<0 or x+(w or 1)>12 or y+(h or 1)>rows:return None
        block=rectangle(x,y,w or 1,h or 1)
        if fixed & block:return None
        fixed|=block
        for j in range(y,y+(h or 1)):edges[j]=max(edges[j],x+(w or 1))
        if not w:unknown.append(i)
    groups={pool:[(w,h,group,item_weights[list(group)].sum()) for (w,h),group in shape_groups(pool)]
            for pool in set(pools)|{hidden_pool}}
    placements={}
    for i in unknown:
        x,y=anchors[i][:2];anchor=rectangle(x-1,y-1,1,1)
        options=[]
        for w,h,group,mass in groups[pools[i]]:
            for left in range(max(0,x-w),min(x,13-w)):
                for top in range(max(0,y-h),min(y,rows+1-h)):
                    mask=rectangle(left,top,w,h)^anchor
                    if not mask & fixed:options.append((mask,group,mass/(w*h)))
        if not options:return None
        placements[i]=options
    unknown.sort(key=lambda i:len(placements[i]))
    ranges={k:(lo,hi) for k,lo,hi in facts}
    area_min,area_max=ranges.get('全部/占格',(0,12*rows))
    n_min,n_max=ranges.get('全部/件数',(1,12*rows))
    totals=[];batches=[];masses=[];red_counts=[];draw_cache={}
    clues=[(*key.split('/'),lo) for key,lo,hi in facts if lo==hi and
           key.split('/')[1] in ('总价','单件均价','每格均价')]
    options={}
    if clues:
        for entries in groups.values():
            for _,_,group,_ in entries:
                if group in options:continue
                prices={}
                for i in group:prices.setdefault(PRICE[i],[]).append(i)
                options[group]=prices
    fixed_grade=fixed_pair(facts,GRADES) if board_only and conditional else None
    conditioned=sampler(fixed_grade,GRADE,AREA,PRICE,item_weights,control) if fixed_grade else None
    # Add exact subtotals once. Identities still witness position and
    # cross-cutting clues. Never sum overlapping grade and category totals.
    residual=PRICE.copy()
    accounted=np.zeros(len(PRICE),bool)
    fixed_sum=0
    for k,lo,hi in facts:
        if lo!=hi or not k.endswith('/总价'):continue
        mask=catalog_mask(k.split('/')[0])
        if mask is None or (mask&accounted).any():continue
        accounted|=mask
        residual[mask]=0
        fixed_sum+=int(lo)
    per_layout=96 if board_only and clues and not conditioned else 32
    if conditional:
        restrictions=hidden_choices(facts,groups[hidden_pool],item_weights)
        direct=subtotals==2
        solver=SubtotalSampler(clues,facts,item_weights,direct,control=control) if subtotals and clues else None
        structural=() if direct and solver else tuple(f for f in facts if f[0].split('/')[1] not in ('总价','单件均价','每格均价')) if solver else facts
        # Spend the budget on independent half-board draws instead of
        # replicating the few matching pairs within a single layout.
        wide_join=board_only and not solver and not conditioned and joint_averages(facts)
        split=getattr(control,'split_sampler',None) if wide_join and not subtotals else None
        if wide_join:per_layout=32
        if direct and solver:per_layout=8
        features,targets=exact_features(structural,12*rows)
        required=next((catalog_mask(k.split('/')[0]) for k,lo,hi in structural
                       if lo==hi and k.split('/')[1] in ('单件均价','每格均价')),None)
        cdfs={};join_cache={}
        if isinstance(getattr(control,'join_tables',None),dict):
            join_cache=control.join_tables.setdefault(structural,{})
        for entries in groups.values():
            for _,_,group,_ in entries:
                if group not in cdfs:
                    if solver:solver.register(group)
                    ids=np.asarray(group)
                    cdf=np.cumsum(item_weights[ids])
                    cdfs[group]=(ids,cdf/cdf[-1])
        for group,prob in restrictions.values():
            if prob and group not in cdfs:
                if solver:solver.register(group)
                ids=np.asarray(group)
                cdf=np.cumsum(item_weights[ids])
                cdfs[group]=(ids,cdf/cdf[-1])
    @lru_cache(maxsize=8192)
    def hidden_fits(free):
        y,x=divmod((free & -free).bit_length()-1,12)
        fits=[]
        for w,h,group,mass in groups[hidden_pool]:
            if x+w<=12 and y+h<=rows:
                mask=rectangle(x,y,w,h)
                if mask&free==mask:fits.append((mask,group,mass))
        return fits
    from auction.solver.inference import min_pieces
    dimensions=tuple((w,h) for w,h,g,m in groups[hidden_pool])
    can_fill_singles=any(w==h==1 for w,h,_,_ in groups[hidden_pool])
    largest=max((w*h for w,h,_,_ in groups[hidden_pool]),default=0)
    peak=next(((key.split('/')[1],lo,hi) for key,lo,hi in facts
               if key in ('全部/最高品质单件占格','全部/最高品质单价')),None) if board_only else None
    if peak:
        field=AREA if peak[0]=='最高品质单件占格' else PRICE
        target_items=(field>=peak[1])&(field<=peak[2])
        min_grade=max((min(GRADE[list(g)]) for g in pools),default=0)
        min_grade=max(min_grade,int(ranges.get('全部/最高品质',(0,4))[0]))
        max_grade=int(ranges.get('全部/最高品质',(0,4))[1])
        witness=target_items&(GRADE>=min_grade)&(GRADE<=max_grade)
        shapes={(ITEMS[i]['w'],ITEMS[i]['h']) for i in hidden_pool if witness[i]}
        locations=tuple(rectangle(x,y,w,h) for w,h in shapes for y in range(rows-h+1) for x in range(13-w))
        @lru_cache(maxsize=8192)
        def witness_space(free):
            return any(free&mask==mask for mask in locations)
        @lru_cache(maxsize=4096)
        def can_witness(group):
            return any(witness[i] for i in group)
        @lru_cache(maxsize=4096)
        def peak_groups(group,rank):
            choices=tuple(i for i in group if GRADE[i]<=rank)
            yes=tuple(i for i in choices if witness[i] and GRADE[i]==rank)
            no=tuple(i for i in choices if i not in yes)
            total=item_weights[list(group)].sum()
            keep=item_weights[list(choices)].sum() if choices else 0.
            prob=item_weights[list(yes)].sum()/keep if yes else 0.
            return choices,yes,no,keep/total,prob
    @lru_cache(maxsize=65536)
    def completion_mass(free,low,high):
        area=free.bit_count()
        if not free:return float(low<=0<=high)
        if high<=0 or low>area or area>high*largest:return 0.
        if area<=24 and high<area and min_pieces(free,dimensions)>high:return 0.
        fits=hidden_fits(free)
        if not fits:return 0.
        if low<=1 and high>=area and any(mask.bit_count()==1 for mask,_,_ in fits):return 1.
        if control:
            control.visits8=getattr(control,'visits8',0)+1
            if not control.visits8%128:control.check()
            if control.visits8>18000:raise OverflowError
        elif completion_mass.cache_info().misses>18000:raise OverflowError
        return sum(m*completion_mass(free^mask,max(0,low-1),high-1) for mask,_,m in fits)/sum(p[2] for p in fits)
    # Scope memoization to one search, never to a later frame or another board.
    if board_only and control is not None and hasattr(control,'geometry8'):
        control.visits8=0
        if control.geometry8 is None:
            control.geometry8=(hidden_fits,completion_mass)
        else:
            hidden_fits,completion_mass=control.geometry8
    def draw(group):
        if len(group)==1:return group[0]
        if group not in draw_cache:
            weight=item_weights[list(group)]
            draw_cache[group]=np.cumsum(weight/weight.sum())
            draw_cache[group][-1]=1
        return np.asarray(group)[np.searchsorted(draw_cache[group],rng.random(per_layout))]
    floors,caps=domain or (edges,(12,)*rows)
    minimum=np.maximum(floors,edges)
    if plans is None:
        area_min=max(1,int(np.ceil(area_min)),prefix_minimum(minimum))
        area_max=min(int(area_max),prefix_capacity(caps))
        if area_min>area_max:return None
    prior_mass=getattr(control,'prior_mass',None)
    counted=None
    if board_only and conditional and plans is None and n_min==n_max and n_min>len(pools):
        counted=getattr(control,'counted_draw',None)
        if counted is None:
            counted=fixed_count_draws(groups[hidden_pool])
            if control is not None:control.counted_draw=counted
    scales=(getattr(control,'tilt',None),)
    counts=getattr(control,'size_counts',None)
    if scales[0] and counts and len(counts)>1:
        # Explore lower count solutions as well as the modal one. Every
        # proposal has full support and its own inverse correction below.
        scales=tuple(tuple(s*factor if i in counts else s for i,s in enumerate(scales[0]))
                     for factor in (1.,.5,.25,.125))
    for batch,profile in enumerate(profiles):
        if control:control.check()
        positions=[(y-1)*12+x-1 for x,y,w,h in anchors]
        layout_mass=1.
        target=max(area_min,min(area_max,int(sum(profile)))) if plans is None else 0
        board=(1<<target)-1
        if board_only and control and getattr(control,'area_ratio',None) and plans is None:
            layout_mass*=control.area_ratio[target]
        layout_mass*=bottom_empty_weight(board,history)
        free=board^fixed
        slots=list(pools)
        if plans is not None:
            plan,where,_=plans[batch]
            slots=list(plan);positions=list(where)
            free=0;layout_mass=control.plan_mass[batch] if hasattr(control,'plan_mass') else 1.
        for i in (unknown if plans is None else ()):
            fits=[p for p in placements[i] if p[0]&free==p[0]]
            if not fits:break
            mask,slots[i],_=geometry.choices(fits,weights=[p[2] for p in fits])[0]
            block=mask | (1<<positions[i])
            positions[i]=(block&-block).bit_length()-1
            free^=mask
        else:
            need_peak=bool(peak) and not any(can_witness(g) for g in slots)
            if need_peak and not witness_space(free):continue
            batch_lo,batch_hi=n_min,n_max
            # When only Z count is missing, stratify by total number of slots.
            # Correct the proposal by its inverse probability; no red quota.
            if board_only and plans is None and all(g+'/件数' in ranges and ranges[g+'/件数'][0]==ranges[g+'/件数'][1] for g in 'CBAS') and 'Z/件数' not in ranges:
                base=sum(int(ranges[g+'/件数'][0]) for g in 'CBAS')
                lo=max(int(batch_lo),base,len(slots))
                hi=min(int(batch_hi),len(slots)+free.bit_count())
                if hi<lo:continue
                proposal=[.6**(n-lo)+.1/(hi-lo+1) for n in range(lo,hi+1)]
                batch_lo=batch_hi=geometry.choices(range(lo,hi+1),weights=proposal)[0]
                layout_mass*=sum(proposal)/proposal[batch_lo-lo]
            if board_only and room_counts:
                # Forced footprints and the occupied area bound the number of
                # slots before any catalog identities have to be sampled.
                certain_n=[0]*5;certain_a=[0]*5
                for group in slots:
                    g=GRADE[group[0]]
                    if all(GRADE[i]==g for i in group):
                        certain_n[g]+=1
                        certain_a[g]+=AREA[group[0]]
                count_bounds=[];area_bounds=[]
                for g,grade in enumerate(GRADES):
                    lo,hi=ranges.get(grade+'/件数',(0,target))
                    if g>=3:
                        room_lo,room_hi=room_counts[g-3]
                        lo,hi=max(lo,room_lo),min(hi,room_hi)
                    amin,amax=ranges.get(grade+'/占格',(0,target))
                    count_bounds.append((max(certain_n[g],lo),hi))
                    area_bounds.append((max(certain_a[g],amin),amax))
                area_floor=sum(a for a,_ in area_bounds)
                if area_floor>target:continue
                caps=[min(hi,min(area_bounds[g][1],target-area_floor+area_bounds[g][0])-certain_a[g]+certain_n[g])
                      for g,(_,hi) in enumerate(count_bounds)]
                if any(lo>hi for (lo,_),hi in zip(count_bounds,caps)):continue
                batch_lo=max(batch_lo,sum(lo for lo,_ in count_bounds))
                batch_hi=min(batch_hi,sum(caps))
            if counted and free.bit_count()>22:
                layout_mass*=counted(free,int(n_min)-len(slots),geometry,slots,positions,prior_mass)
                if not layout_mass:continue
                free=0
            guide=conditional and bool(free) and (batch_hi==batch_lo or board_only and (batch_hi<len(slots)+free.bit_count() or batch_lo>len(slots)+1))
            if guide:
                try:
                    layout_mass*=completion_mass(free,max(0,int(batch_lo)-len(slots)),int(batch_hi)-len(slots))
                except OverflowError:
                    # The unguided proposal still has the original catalog law.
                    guide=False
                if not layout_mass:continue
            while free and len(slots)<batch_hi:
                fits=hidden_fits(free)
                if can_fill_singles and len(slots)+free.bit_count()<=batch_hi and len(slots)+1>=batch_lo:guide=False
                tilt=scales[batch%len(scales)] if not guide else None
                if prior_mass and fits:
                    if tilt:
                        fits=[(mask,g,m*tilt[mask.bit_count()]) for mask,g,m in fits]
                    layout_mass*=sum(t[2] for t in fits)/prior_mass(free)
                if guide:
                    low=max(0,int(batch_lo)-len(slots)-1)
                    high=int(batch_hi)-len(slots)-1
                    fits=[(mask,g,m*completion_mass(free^mask,low,high)) for mask,g,m in fits]
                if not fits:break
                probabilities=[p[2] for p in fits]
                if need_peak:
                    kept=[p for p in fits if can_witness(p[1]) or witness_space(free^p[0])]
                    if not kept:break
                    layout_mass*=sum(p[2] for p in kept)/sum(probabilities)
                    fits=kept
                    probabilities=[p[2] for p in fits]
                    if not sum(probabilities):break
                if board_only and not guide and batch_hi<len(slots)+free.bit_count():
                    slots_left=batch_hi-len(slots)
                    desired=free.bit_count()/max(1,slots_left)
                    biased=[w*min(6.,max(.2,mask.bit_count()/desired))**min(2.,desired)
                            for (mask,_,w) in fits]
                    chosen=geometry.choices(range(len(fits)),weights=biased)[0]
                    layout_mass*=probabilities[chosen]*sum(biased)/(biased[chosen]*sum(probabilities))
                    mask,group,_=fits[chosen]
                else:mask,group,_=geometry.choices(fits,weights=probabilities)[0]
                if tilt:layout_mass/=tilt[mask.bit_count()]
                if need_peak and can_witness(group):need_peak=False
                positions.append((free&-free).bit_length()-1)
                slots.append(group);free^=mask
            if free or not batch_lo<=len(slots)<=batch_hi:continue
            size_counts=getattr(control,'size_counts',None)
            if size_counts:
                slot_sizes=[AREA[g[0]] for g in slots]
                if any(slot_sizes.count(size) not in counts for size,counts in size_counts.items()):
                    continue
            if conditional and restrictions:
                # The same shape can occur in a visible slot, where the item
                # remains legal. Multiply by the probability of passing the
                # reveal in each hidden slot before conditioning on other clues.
                for j in range(len(pools),len(slots)):
                    if slots[j] in restrictions:
                        slots[j],chance=restrictions[slots[j]]
                        layout_mass*=chance
                        if not layout_mass:break
                if not layout_mass:continue
            size_dp=getattr(control,'size_dp',None) if conditional and not subtotals and not conditioned else None
            size_pair=size_dp.draw(slots,rng,per_layout) if size_dp else NotImplemented
            if size_pair is None:continue
            if peak and conditional and size_pair is NotImplemented:
                # Split on the top grade, then condition on the first witness.
                # These disjoint events account for ties exactly once.
                branches=[]
                for rank in range(min_grade,max_grade+1):
                    parts=[peak_groups(group,rank) for group in slots]
                    remaining=1.;first=[]
                    for _,_,_,_,p in parts:
                        first.append(remaining*p);remaining*=1-p
                    chance=np.prod([part[3] for part in parts])*sum(first)
                    if chance>0:branches.append((parts,first,chance))
                if not branches:continue
                odds=[b[2] for b in branches]
                parts,first,_=geometry.choices(branches,weights=odds)[0]
                selected=geometry.choices(range(len(slots)),weights=first)[0]
                layout_mass*=sum(odds)
                slots=[p[2] if i<selected else p[1] if i==selected else p[0] for i,p in enumerate(parts)]
                for group in slots:
                    if group not in cdfs:
                        ids=np.asarray(group);cdf=np.cumsum(item_weights[ids])
                        cdfs[group]=(ids,cdf/cdf[-1])
                        if solver:solver.register(group)
            if conditional:
                pair=size_pair
                if pair is NotImplemented and conditioned and not solver:
                    pair=conditioned(slots,rng,per_layout)
                if pair is NotImplemented and split is not None:
                    pair=split.draw(slots,rng,per_layout)
                    control.job.info['mean_method']='split'
                if pair is NotImplemented:
                    draws=8192 if wide_join else 4096 if size_counts else 1024
                    pair=matched_picks(slots,cdfs,features,targets,rng,draws,per_layout,required,join_cache)
                if pair is None:continue
                picks,mass=pair
                if solver:mass*=solver.draw(picks,slots,rng)
                # Each layout is one proposal even when the number of
                # conditional item draws differs between strategies.
                mass*=layout_mass/per_layout
            else:
                picks=np.empty((len(slots),per_layout),int)
                for i,group in enumerate(slots):picks[i]=draw(group)
                mass=condition_prices(picks,slots,clues,options,item_weights,rng)
            valid=(mass>0)&compatible_trials(picks,facts,len(pools))
            for g,(lo,hi) in zip((3,4),room_counts):
                n=(GRADE[picks]==g).sum(axis=0)
                valid &= (n>=lo)&(n<=hi)
            if valid.any():
                if adjust_red:
                    reds=(GRADE[picks[:,valid]]==4).sum(axis=0)
                    red_counts.extend(reds)
                    mass[valid]*=red_count_weight(reds)
                if trace is not None:trace.append((picks[:,valid].T.astype(np.int16),tuple(positions)))
                accepted=picks[:,valid]
                totals.extend(fixed_sum+residual[accepted].sum(axis=0))
                batches.extend([batch]*int(valid.sum()))
                masses.extend(mass[valid])
                if on_first is not None:
                    on_first(np.asarray(totals),np.asarray(masses))
                    on_first=None
    if not totals:return None
    trials=np.asarray(totals),np.asarray(batches),np.asarray(masses)
    return (*trials,np.asarray(red_counts)) if adjust_red else trials
