"""Transient reconditioning. Each update is followed by an independent full search."""
from time import monotonic
import numpy as np
from auction.solver.trials import compatible_trials,AREA
from auction.solver.inference import ITEMS

def update(previous,state,job,pools,hidden,facts,area):
    if not previous:return
    old,r=previous
    if (not r.trace or old.entry!=state.entry or old.turn>state.turn or old.rows!=state.rows
        or not old.space or not set(old.facts)<=set(state.facts)
        or old.space.bottom_history!=state.space.bottom_history
        or r.distribution.reliability_source!='本盘组合推演'):return
    # Existing observations must be preserved. A new marker may refine a dashed one.
    anchors=state.space.anchors
    if not set(old.space.anchors)<=set(anchors):return
    # The previous run can now reach the full draw budget. Allow time
    # proportional to the number of batches while keeping fresh search first.
    deadline=min(job.deadline-.3,monotonic()+min(.45,.06+.00025*len(r.trace)))
    allowed=np.zeros((len(pools)+1,len(ITEMS)),bool)
    for j,g in enumerate((*pools,hidden)):allowed[j,list(g)]=True
    batches=[];trace=[];offset=0
    for ids,pos in r.trace:
        job.check()
        if monotonic()>deadline:return
        start=offset;offset+=len(ids)
        if len(pos)<len(anchors):continue
        size=AREA[ids[0]].sum()
        if not area[0]<=size<=area[1]:continue
        cover={}
        for j,(i,k) in enumerate(zip(ids[0],pos)):
            w,h=ITEMS[i]['w'],ITEMS[i]['h']
            for y in range(h):
                for x in range(w):cover[k+12*y+x]=j
        if len(cover)!=size or max(cover,default=-1)+1!=size:continue
        order=[]
        for x,y,w,h in anchors:
            loc=(y-1)*12+x-1
            j=cover.get(loc)
            if j is None or j in order:break
            item=ITEMS[ids[0,j]]
            if w and (pos[j]!=loc or item['w']!=w or item['h']!=h):break
            order.append(j)
        else:
            taken=set(order)
            order.extend(j for j in range(len(pos)) if j not in taken)
            picks=ids[:,order]
            index=np.minimum(np.arange(len(pos)),len(pools))
            valid=allowed[index,picks].all(1)
            if not valid.any():continue
            valid &= compatible_trials(picks.T,facts,len(pools))
            if valid.any():
                batches.append(start+np.flatnonzero(valid))
                trace.append((picks[valid],tuple(pos[j] for j in order)))
    if not batches:return
    ix=np.concatenate(batches)
    v,w,_=r.samples
    if not np.any(w[ix]>0):return
    job.check()
    job.publish(v[ix],w[ix],'旧样本复核 · 待重算',len(trace),r.reds[ix],trace)
    job.info['retained']=len(ix)
