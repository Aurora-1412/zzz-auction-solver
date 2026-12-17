"""Conditional expectation within candidate classes indistinguishable to all clues."""
import numpy as np
from auction.solver.trials import ITEMS, PRICE, catalog_mask

def conditional_table(pools,hidden,facts,weights):
    """Rows are visible slots followed by one general hidden slot.

    Condition on footprint and grade (the red prior depends on grade). Keep
    scope membership and all contributions to price clues, including witnesses.
    No assumption of uniformity or independence across constrained slots.
    """
    keys=[(t['w'],t['h'],t['q']) for t in ITEMS]
    for name,lo,hi in facts:
        scope,kind=name.split('/')
        member=catalog_mask(scope)
        if member is None:return None
        if kind in ('总价','单件均价','每格均价'):
            extra=PRICE
        elif kind in ('最高品质单价','占格最多单价'):
            extra=(PRICE>=lo)&(PRICE<=hi)
        elif kind in ('件数','隐藏件数','占格','轮廓占格','最高品质','最高品质单件占格','占格最多单件占格'):
            extra=member
        else:return None
        keys=[(*k,extra[i] if member[i] else None) for i,k in enumerate(keys)]
    tables={}
    for pool in (*pools,hidden):
        if pool in tables:continue
        row=np.stack((PRICE,PRICE)).astype(float)
        classes={}
        for i in pool:classes.setdefault(keys[i],[]).append(i)
        for ids in classes.values():
            if len(ids)<2:continue
            w=weights[ids]
            if w.sum()>0:
                row[0,ids]=(PRICE[ids]@w)/w.sum()
                row[1,ids]=PRICE[np.asarray(ids)[w>0]].mean()
        tables[pool]=row
    return np.stack([tables[p] for p in (*pools,hidden)],axis=1)

def conditional_values(table,ids):
    visible=table.shape[1]-1
    rows=np.minimum(np.arange(ids.shape[1]),visible)
    return np.stack([v[rows,ids].sum(axis=1) for v in table])
