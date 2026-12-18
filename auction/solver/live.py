"""Fit the current board's clue-equivalent groups without blocking capture."""
from dataclasses import dataclass, replace
from threading import Condition, Thread
from time import monotonic
import logging

import numpy as np
from auction.ui import ladder
from auction.solver import endgame
from auction.history import archive as audit3
from auction.solver import inference as inference8
from auction.solver import particles as particles8

from auction.solver.groups import BoardInfeasible, grouped_price_draws
from auction.solver.model import (PriceDistribution, bounds, catalog_weights, current_distribution,
                              packing_footprint, sample_key, tile_indices, with_outlines, weighted_quantiles)
from auction.solver.trials import board_profiles, partial_trials, receipt_candidates, joint_averages, GRADE, PRICE
from auction.solver.space import ITEMS


FORECAST_SECONDS=10.0
MAX_DRAWS=49152
STRATIFIED_PLAN_LIMIT=200

def footprint(ids,pos):
    return tuple(sorted((int(k),ITEMS[i]['w'],ITEMS[i]['h']) for i,k in zip(ids,pos)))

def ess_of(mass):
    a=np.asarray(mass,dtype=float)
    if not a.size:return 0.
    scale=a.max()
    if scale<=0:return 0.
    a=a/scale
    return float(a.sum()**2/np.sum(a*a))

def layout_weights(trace,mass,squares=None):
    offset=0;groups={}
    for ids,pos in trace:
        key=footprint(ids[0],pos)
        part=mass[offset:offset+len(ids)]
        groups[key]=groups.get(key,0.)+float(part.sum())
        if squares is not None:
            squares[key]=squares.get(key,0.)+float(part@part)
        offset+=len(ids)
    if trace and offset!=len(mass):raise ValueError('layout trace mismatch')
    return groups

def premium_summary(trace,mass):
    """Expected counts and subtotals from the same weighted identity draws as the ladder."""
    weights=np.zeros(len(ITEMS))
    start=0
    for ids,_ in trace:
        end=start+len(ids)
        weights+=np.bincount(ids.ravel(),weights=np.repeat(mass[start:end],ids.shape[1]),minlength=len(ITEMS))
        start=end
    return tuple((q,float(weights[GRADE==g].sum()),round(float(weights[GRADE==g]@PRICE[GRADE==g])))
                 for g,q in ((3,'S'),(4,'Z')))


class SearchStopped(Exception):
    pass


@dataclass(frozen=True)
class SearchResult:
    distribution: PriceDistribution | None = None
    band: tuple | None = None
    samples: tuple | None = None
    layouts: int = 0
    draws: int = 0
    red_means: tuple = ()
    default_overruled: bool = False
    infeasible: bool = False
    finished: bool = False
    failed: bool = False
    trace: tuple = ()
    reds: object = None
    premium: tuple = ()


class BoardSearch:
    def __init__(self, limits, deadline, observed=None, cases=(), parent=None):
        self.created=monotonic()
        self.cases, self.parent = cases, parent
        self.observed = observed
        self.limits = limits
        self.deadline = deadline
        self.result = SearchResult()
        self.cancelled = False

    def check(self):
        if self.parent:self.parent.check()
        if self.cancelled or monotonic() >= self.deadline:
            raise SearchStopped

    def current(self):
        if not self.result.finished and monotonic() >= self.deadline:
            self.cancelled = True
            self.result = replace(self.result, finished=True)
        return self.result

    def publish(self, values, mass, source, layouts, reds, trace=()):
        self.check()
        mass = np.asarray(mass, dtype=float)
        mass /= mass.sum()
        band = tuple(int(round(v/50)*50) for v in weighted_quantiles(values, mass, [.1,.9]))
        expected=values
        mean=None
        if source in ('布局穷举·物品抽样','本盘组合推演') and getattr(self,'integrated',None):
            expected,uniform=np.concatenate(self.integrated,axis=1)
            self.info['uniform_mean']=round(float(uniform@mass))
            mean=round(float(expected@mass))
            self.info['conditional_mean']=mean
        dist = current_distribution(values, mass, source, mean)
        if mean is not None:dist=replace(dist,uniform_mean=self.info['uniform_mean'])
        dist=replace(dist,red_mix=ladder.red_mix(dist.steps,values,mass,reds))
        split=[]
        means={}
        for n in map(int,np.unique(reds)):
            ix=reds==n
            if mass[ix].sum()>0:
                split.append((n,float(mass[ix].sum()),ladder.select(ladder.curve(values[ix],mass[ix]))))
        trace=tuple(trace)
        keys=getattr(self,'two_layouts',()) if source=='布局穷举·物品抽样' else ()
        squares={} if keys else None
        groups=layout_weights(trace,mass,squares)
        if keys:
            # Weight concentration within each layout, separate from the
            # concentration of probability across layouts. Zero means no hits.
            detail=tuple((groups[k],groups[k]**2/squares[k]) if squares.get(k,0)>0
                         else (0.,0.) for k in keys)
            dist=replace(dist,layout_detail=detail)
        if groups:layouts=len(groups)
        le=ess_of(list(groups.values()))
        dist=replace(dist,split=tuple(split),ess=ess_of(mass),layout_ess=le)
        for n in (0,1,2):
            ix=reds==n
            if ix.any():means[n]=round(float(np.average(expected[ix],weights=mass[ix])))
        if hasattr(self,'info'):
            ms=round(1000*(monotonic()-self.created))
            self.info.setdefault('first_ms',ms)
            self.info['publish_ms']=ms
        # Convolution stores only one representative identity per total.
        premium=premium_summary(trace,mass) if trace and source in ('本盘组合推演','布局穷举·物品抽样','布局与物品穷举') else ()
        self.check()
        self.result = SearchResult(dist, band, (values,mass,None), layouts, len(values),
                                   tuple(means.items()), self.result.default_overruled,trace=trace,reds=reds,premium=premium)


class SamplingSlice:
    def __init__(self, job, deadline):
        self.job, self.deadline = job, deadline
        self.geometry8=None
        self.join_tables={}

    def check(self):
        self.job.check()
        if monotonic() >= self.deadline:raise TimeoutError


def solve_board(state, job):
    # All conditional estimates share the main job's wall-clock deadline.
    main_end = job.deadline - (min(1.4, max(0.,job.deadline-monotonic())*.25) if job.cases else 0.)
    try:
        sample_board(state,job,main_end)
    except BoardInfeasible:
        if job.observed is None:raise
        job.result=SearchResult(default_overruled=True)
        sample_board(job.observed,job,main_end)
    means=dict(job.result.red_means)
    missing=[(n,case) for n,case in job.cases if n not in means]
    for index,(n,case) in enumerate(missing):
        job.check()
        now=monotonic()
        end=now+(job.deadline-now)/(len(missing)-index)
        branch=BoardSearch(None,end,parent=job)
        try:sample_board(case,branch,end)
        except BoardInfeasible:means[n]=None
        except SearchStopped:pass
        if branch.result.distribution:means[n]=branch.result.distribution.mean
        job.result=replace(job.result,red_means=tuple(means.items()))


def sample_board(state, job, end):
    job.two_layouts=()
    space = state.space
    facts = with_outlines(state.facts,space)
    if space.covered_count is not None:
        facts = (*facts, ('全部/件数',space.covered_count,space.covered_count))
    area = bounds(state.tiles,facts,state.rows,space.free_caps,metric='area')
    if not area:raise BoardInfeasible
    floors,widths=packing_footprint(state)
    if sum(widths)<area[0]:widths=(12,)*state.rows
    if sum(floors)>area[1]:raise BoardInfeasible
    allowed = np.array(receipt_candidates(facts))
    if any(k=='Z/件数' and hi==0 for k,lo,hi in facts):
        allowed &= np.array([i['q']!='Z' for i in ITEMS])
    pools = tuple(tuple(i for i in tile_indices(t) if allowed[i]) for t in state.tiles)
    original=allowed.copy()
    pools,allowed=inference8.prune(facts,pools,allowed)
    # Eliminate grades already fully accounted for before proposing new slots.
    forced=[{ITEMS[i]['q'] for i in pool} for pool in pools]
    exhausted=set()
    for key,lo,hi in facts:
        grade,kind=key.split('/')
        if grade not in tuple('CBASZ') or kind not in ('件数','占格'):continue
        used=sum(1 if kind=='件数' else min(ITEMS[i]['w']*ITEMS[i]['h'] for i in pool)
                 for pool,known in zip(pools,forced) if known=={grade})
        if used>hi:raise BoardInfeasible
        if used==hi:exhausted.add(grade)
    hidden=tuple(i for i in range(len(ITEMS)) if allowed[i] and ITEMS[i]['q'] not in exhausted)
    pools=tuple(tuple(i for i in pool if len(known)==1 or ITEMS[i]['q'] not in exhausted)
                for pool,known in zip(pools,forced))
    if any(not pool for pool in pools):raise BoardInfeasible
    from auction.solver.size_prior import calibrated
    weights = calibrated(audit3.adjust(catalog_weights(sample_key(state)),state.entry),state.entry,space.anchors,state.rows)
    job.info=dict(version=97,packing="row_major_prefix",reference_high_used=False,red_multiplier=1.0,facts=facts,tiles=state.tiles,reference=state.reference,anchors=space.anchors,rows=state.rows,entry=state.entry,turn=state.turn,
                  catalog=weights.tolist(),area=area,history=space.bottom_history)
    from auction.solver.means import branches,make_sampler,narrow_domains,resolved
    domains=narrow_domains(branches(facts,state.rows*12),pools,hidden,area[1],job)
    if domains:
        if not all(domains.values()):raise BoardInfeasible
        facts=resolved(facts,domains)
        job.info.update(mean_branches=domains,facts=facts)
    particles8.update(getattr(job,'previous',None),state,job,pools,hidden,facts,area)
    job.previous=None
    from auction.solver.trials import fitting_mass,proposal_scale
    prior=tuple(i for i,it in enumerate(ITEMS) if allowed[i] or (original[i] and it['q'] in exhausted))
    job.prior_mass=fitting_mass(prior,weights) if prior!=hidden else None
    plans=endgame.enumerate_space(space.anchors,pools,hidden,state.rows,area,facts,weights,space.bottom_history,job)
    trace=[]
    if plans==[]:raise BoardInfeasible
    if plans:
        exact=endgame.identities(plans,weights,facts,len(pools),job)
        source='布局与物品穷举'
        if exact is None:
            exact=inference8.convolve(plans,weights,facts,len(pools),job)
            source='布局穷举·价格卷积'
            if exact:job.info['representative_trace']=True
        if exact:
            vs,ms,rs,ids,spots=zip(*exact)
            job.publish(np.concatenate(vs),np.concatenate(ms),source,len(exact),np.concatenate(rs),zip(ids,spots))
            return
        if exact==[]:raise BoardInfeasible
        probs=np.asarray([q for s,p,q in plans]);probs/=probs.sum()
    job.info['enumerated_layouts']=len(plans or ())
    # Sample layouts and item identities from one fixed, room-calibrated prior.
    cycle=None
    if plans and len(plans)<STRATIFIED_PLAN_LIMIT:
        distinct={footprint([g[0] for g in slots],pos) for slots,pos,_ in plans}
        # Cover every plan at least once, then allocate more draws to heavy plans.
        # Scores carry p/q so that rare layouts do not become artificially common.
        quotas=1+np.floor(probs*max(200,len(plans))).astype(int)
        if len(plans)==len(distinct)==2:
            # Give both geometries four proposals per batch, even with very
            # uneven priors. correction below restores the original odds.
            job.two_layouts=tuple(sorted(distinct))
            quotas=np.array([4,4])
        cycle=np.repeat(np.arange(len(plans)),quotas)
        correction=probs*len(cycle)/quotas
        cursor=0
    job.info['fixed_catalog']=True
    rng = np.random.default_rng(53073)
    has_price = any(key.split('/')[1] in ('每格均价','单件均价','总价') for key,_,_ in facts)
    values,masses,red_counts=[],[],[]
    draws=0
    last_update=0.
    control = SamplingSlice(job, min(end-.2,monotonic()+max(.25,min(3.,(end-monotonic())*.35))))
    counts={k:int(lo) for k,lo,hi in facts if lo==hi and k.endswith('/件数')}
    tight=all(g+'/件数' in counts for g in 'CBAS') and len(pools)>=16 and all(x[2] for x in space.anchors)
    from auction.solver.marginal import conditional_table,conditional_values
    table=conditional_table(pools,hidden,facts,weights)
    job.integrated=[]
    if plans and len(domains)==2 and len(plans)<=16:
        from auction.solver import paired_means as means95
        size=min(12288,MAX_DRAWS//len(plans))
        proposals=means95.sample(plans,weights,facts,len(pools),domains,job,end,size)
        if proposals:
            vs,ms,rs,ids,spots=zip(*proposals)
            mass=np.concatenate(ms)
            if np.isfinite(mass).all() and np.any(mass>0):
                job.info.update(mean_method='paired_dp',projection_attempts=size*len(plans))
                if table is not None:job.integrated=[conditional_values(table,g) for g in ids]
                job.publish(np.concatenate(vs),mass,'布局穷举·物品抽样',len(ids),np.concatenate(rs),zip(ids,spots))
                return
    # Slot dimensions are fixed before any identities are drawn. A rounded
    # size-specific mean often allows only a few item counts.
    from auction.solver.means import size_counts
    control.prior_mass=job.prior_mass
    if job.prior_mass and hidden and not plans:
        control.tilt=proposal_scale(hidden,weights,weights[list(prior)].sum())
    control.size_counts=size_counts(domains,area[1])
    if not all(control.size_counts.values()):raise BoardInfeasible
    if control.size_counts and {k.split('/')[0] for k in domains}=={f'{s}格' for s in control.size_counts}:
        from weakref import proxy
        from auction.solver.size_totals import SizeTotals,size_targets
        peak_size=next((lo for k,lo,hi in facts if k=='全部/最高品质单件占格' and lo==hi),None)
        # Keep the large tables local to this call, outside the geometry cache's cycles.
        size_dp=SizeTotals(size_targets(domains),weights,control.check,peak_size)
        control.size_dp=proxy(size_dp)
        job.info['mean_method']='size_red_dp'
    control.area_ratio={} if tight and not plans else None
    control.split_sampler=make_sampler(facts,weights,state.rows*12,len(pools),domains) if len(domains)==2 else None
    use_subtotals=False
    join_attempts=8 if joint_averages(facts) else 4
    # Most layouts can be rejected cheaply. Give the exact join a chance
    # to see a compatible layout before falling back to subtotal proposals.
    if control.size_counts:join_attempts=64
    job.info.update(join_attempts=join_attempts,subtotal_fallback=False)
    fixed_total = counts.get('全部/件数',0)>len(pools) and area[1]-space.used>22
    # The fast count sampler rejects incomplete paths before drawing identities.
    batch_size=96 if fixed_total and not plans else 8
    for attempt in range(2048):
        try:
            control.check()
            if attempt==join_attempts and not values and has_price:
                use_subtotals=True
                job.info['subtotal_fallback']=True
            batch_trace=[]
            if cycle is not None:
                if not cursor:rng.shuffle(cycle)
                indices=cycle[cursor:cursor+8]
                cursor=(cursor+len(indices))%len(cycle)
                control.plan_mass=correction[indices]
                chosen=[plans[i] for i in indices]
            else:
                chosen=[plans[i] for i in rng.choice(len(plans),8,p=probs)] if plans else None
            profiles = np.zeros((len(chosen),state.rows),int) if plans else board_profiles(floors,area,batch_size,rng,widths,control.area_ratio)
            if not len(profiles):raise BoardInfeasible
            trials = partial_trials(space.anchors,pools,hidden,facts,profiles,weights,(),
                                   conditional=True, board_only=True, domain=(floors,widths), history=space.bottom_history, seed=43081+attempt,
                                   subtotals=(1,2,0)[attempt%3] if use_subtotals else 0,control=control,adjust_red=True,plans=chosen,trace=batch_trace)
        except TimeoutError:
            break
        if trials is None:continue
        totals, batches, mass, reds = trials
        valid = np.isfinite(mass) & (mass>0)
        if not valid.any():continue
        if valid.sum()>MAX_DRAWS-draws:
            valid[np.flatnonzero(valid)[MAX_DRAWS-draws:]]=False
        start=0
        for ids,pos in batch_trace:
            keep=valid[start:start+len(ids)];start+=len(ids)
            if keep.any():
                kept=ids[keep]
                trace.append((kept,pos))
                if table is not None:job.integrated.append(conditional_values(table,kept))
        red_counts.append(reds[valid])
        values.append(totals[valid])
        masses.append(mass[valid])
        draws+=len(masses[-1])
        done=draws>=MAX_DRAWS
        if done or monotonic()-last_update>=.25 or len(values)==1:
            last_update=monotonic()
            job.publish(np.concatenate(values),np.concatenate(masses),'布局穷举·物品抽样' if plans else '本盘组合推演',len(trace),np.concatenate(red_counts),trace)
        # Once sampling succeeds, spend the remaining budget improving it.
        control.deadline = end-.2
        if done:return
    if values and job.result.draws!=sum(map(len,values)):
        job.publish(np.concatenate(values),np.concatenate(masses),'布局穷举·物品抽样' if plans else '本盘组合推演',len(trace),np.concatenate(red_counts),trace)
    if job.result.distribution is not None:
        if job.result.distribution.reliability_source=='旧样本复核 · 待重算':
            job.result=SearchResult()
        else:return

    # Tight receipts can make random proposals too rare. Find legal group
    # configurations, then sample interchangeable values within each one.
    scenarios = {}
    profiles = board_profiles(floors,area,12,rng,widths)
    for profile in profiles:
        job.check()
        remaining = end-monotonic()
        if remaining<.35:break
        try:
            draw = grouped_price_draws(space.anchors,pools,hidden,state.rows,facts,weights,
                                       int(profile.sum()), min(end-.15,monotonic()+3.8),rng,(floors,widths),space.bottom_history)
        except BoardInfeasible:
            # Failure inside a visually estimated footprint does not disprove
            # the receipts. Keep the preliminary estimate until new evidence.
            if widths[-1]==0 or floors!=space.right_edges:return
            raise
        if draw is None:continue
        signature, totals, mass, reds, record = draw
        if signature in scenarios:continue
        trace.append(record)
        scenarios[signature] = totals, mass, reds
        outcomes, odds, red_array = map(np.concatenate,zip(*scenarios.values()))
        job.publish(outcomes,odds,'可行摆放粗估',len(scenarios),red_array,trace)


class LiveForecast:
    # Leave time for recognition of the next frame and a display refresh.
    def __init__(self, seconds=FORECAST_SECONDS):
        self.seconds = seconds
        self.condition = Condition()
        self.state = self.key = self.job = None
        self.closed = False
        self.thread = Thread(target=self.run, name='board-forecast', daemon=True)
        self.thread.start()

    def request(self, state, limits, started, observed=None, cases=()):
        def lower_only(s):
            if not getattr(s,'reference',None):return s
            return s._replace(reference=(s.reference[0],))
        key = lower_only(state)
        if state is not None and getattr(state, 'turn', 0) >= 2 and state.space:
            # Stage changes and the reference high do not alter a late-round proposal.
            space = state.space
            key = (state.entry, state.tiles, state.facts, state.floors, state.rows,
                   state.reference and state.reference[0], space.anchors, space.right_edges,
                   space.free_caps, space.covered_count, packing_footprint(state),space.bottom_history)
        with self.condition:
            if key is not None:key=(key,lower_only(observed),tuple(n for n,_ in cases))
            if self.key != key:
                if self.job:
                    self.job.cancelled = True
                previous=(self.state,self.job.result) if self.job and self.state and state and self.job.result.draws else None
                self.key = key
                self.state = state
                self.job = BoardSearch(limits, started + self.seconds, observed, cases) if state is not None else None
                if self.job:self.job.previous=previous
                self.condition.notify()
            return self.job

    def clear(self):
        self.request(None, None, 0)

    def close(self):
        with self.condition:
            if self.job:
                self.job.cancelled = True
            self.closed = True
            self.condition.notify()

    def run(self):
        previous = None
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.closed or self.job is not None and self.job is not previous)
                if self.closed:
                    return
                state, job = self.state, self.job
            previous = job
            failed = False
            try:
                job.check()
                solve_board(state,job)
            except SearchStopped:
                pass
            except BoardInfeasible:
                job.result = SearchResult(infeasible=True)
            except Exception:
                logging.exception('Current-board forecast failed')
                failed = True
            finally:
                job.previous=None
                if job.result.distribution and job.result.distribution.reliability_source=='旧样本复核 · 待重算':
                    job.result=SearchResult()
                job.result = replace(job.result, finished=True, failed=failed)
