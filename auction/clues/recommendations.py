"""One-step reduction of the weighted central 90% price interval, by layout folds."""
import numpy as np
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
import logging
from auction.clues.rules import rule, prefers_unmarked
from auction.solver.space import ITEMS


def bounds(y,w):
    o=np.argsort(y)
    c=w[o].cumsum()
    return y[o[np.searchsorted(c,c[-1]*np.array([.05,.95]))]]

def summary(y,w,lo,hi):
    span=hi-lo
    misses=np.maximum(lo-y,0)+np.maximum(y-hi,0)
    return np.array([np.sum(w*span),np.sum(w*(misses==0)),np.sum(w*(span+20*misses))])/w.sum()

def bands(y,w,label,n):
    # Group by response then sort by total. Endpoints include atoms.
    order=np.lexsort((y,label))
    keys,starts=np.unique(label[order],return_index=True)
    c=np.r_[0.,w[order].cumsum()]
    base=c[starts]
    mass=np.diff(np.r_[base,c[-1]])
    ix=np.searchsorted(c,base[:,None]+mass[:,None]*[.05,.95])-1
    ix=np.clip(ix,starts[:,None],(np.r_[starts[1:],len(order)]-1)[:,None])
    result=np.full((n,2),np.nan)
    result[keys]=y[order[ix]]
    return result

def bucket(a,w):
    # 16 approximately equal-mass bands. Never separate identical answers.
    vals,ids=np.unique(a,return_inverse=True)
    if len(vals)<=16:return ids
    m=np.bincount(ids,weights=w)
    return np.minimum(15,((np.cumsum(m)-m*.5)*(16/m.sum())).astype(int))[ids]

def compare(y,w,fold,merged,base,fallback,width0):
    # Group using only observable answers. Keep each geometry in one fold.
    _,z=np.unique(merged,return_inverse=True)
    k=z.max()+1
    if k==1:return 0.,0.,base[1]
    lo,hi=bands(y,w,z,k)[z].T
    width=summary(y,w,lo,hi)[0]
    test=np.zeros(3)
    for i,defaults in enumerate(fallback):
        mask=fold!=i
        train=bands(y[mask],w[mask],z[mask],k)
        train[np.isnan(train[:,0])]=defaults
        lo,hi=train[z[~mask]].T
        test+=w[~mask].sum()*summary(y[~mask],w[~mask],lo,hi)
    return float(width0-width),float(base[2]-test[2]),float(test[1])

@dataclass
class Batch:
    y:np.ndarray
    w:np.ndarray
    ids:np.ndarray
    layout:np.ndarray
    known:int
    items:list

class Evaluate:
    def __init__(self,b,seed=42):
        self.b=b
        self.arr={}
        self.catalog={}
        for key in ('q','w','h','price','cat'):
            a=[it[key] for it in b.items]
            if key=='q':a=['CBASZ'.index(v) for v in a]
            if key=='cat':
                self.cats=sorted(set(a))
                a=[self.cats.index(v) for v in a]
            self.catalog[key]=np.array(a+[-1])
        self.catalog['area']=self.catalog['w']*self.catalog['h']
        self.catalog['area'][-1]=0
        y,w=b.y,b.w
        self.limits=bounds(y,w)
        self.width=np.diff(self.limits)[0]
        layouts,inverse=np.unique(b.layout,return_inverse=True)
        if len(layouts)<8:raise ValueError('Not enough layouts')
        f=self.fold=np.random.default_rng(seed).permutation(len(layouts))[inverse]%4
        self.base=np.zeros(3);self.fallback=[]
        for i in range(4):
            mask=f!=i
            lo,hi=bounds(y[mask],w[mask]);self.fallback.append([lo,hi])
            self.base+=w[~mask].sum()*summary(y[~mask],w[~mask],lo,hi)
    def feature(self,key):
        if key not in self.arr:self.arr[key]=self.catalog[key][self.b.ids]
        return self.arr[key]
    def scalar(self,a):
        return compare(self.b.y,self.b.w,self.fold,bucket(a,self.b.w),self.base,self.fallback,self.width)
    def measure(self,scope,measure):
        b=self.b
        if measure=='最高品质':return self.scalar(self.feature('q').max(axis=1))
        if scope=='全部':mask=b.ids>=0
        elif scope in 'CBASZ':mask=self.feature('q')=='CBASZ'.index(scope)
        elif scope in self.cats:mask=self.feature('cat')==self.cats.index(scope)
        elif scope.endswith('格'):mask=self.feature('area')==int(scope[:-1])
        else:raise ValueError(scope)
        if measure=='件数':a=mask.sum(1)
        elif measure=='占格':a=np.sum(self.feature('area')*mask,axis=1)
        elif measure in ('总价','单件均价','每格均价'):
            a=np.sum(self.feature('price')*mask,axis=1)
            if measure!='总价':
                den=mask.sum(1) if measure=='单件均价' else np.sum(self.feature('area')*mask,axis=1)
                a=np.where(den>0,np.floor((100*a)/np.maximum(den,1)+.5),-1)
        else:raise ValueError(measure)
        return self.scalar(a)

    def visible_cost(self,e,prior):
        """Pool multi-item answers by the sum implied by just the fields revealed."""
        c=self.catalog
        if 'id' in e.fields or e.measure=='单价':return c['price']
        if e.measure=='单件占格':return c['area']
        fields=[]
        for field in e.fields:
            fields.extend(('w','h') if field=='shape' else (field,))
        features=np.stack([c[k][:-1] for k in fields],axis=1)
        _,key=np.unique(features,axis=0,return_inverse=True)
        weight=np.maximum(1e-20,prior)
        price=c['price'][:-1]
        mean=np.bincount(key,weights=price*weight)/np.bincount(key,weights=weight)
        return np.r_[np.rint(mean[key]).astype(np.int64),0]

    def answers(self,rows,weight,answer,categorical=False):
        # Compress large answer spaces without using the simulated total.
        if categorical:
            _,j=np.unique(answer,return_inverse=True)
            common=np.bincount(j,weights=weight)[j]>.025
            merged=np.where(common,answer,1+answer//1024)
        else:
            merged=bucket(answer,weight)
        return compare(self.b.y[rows],weight,self.fold[rows],merged,self.base,self.fallback,self.width)

    def reveal(self,e,prior):
        b=self.b
        valid=b.ids>=0
        if e.scope in self.cats:valid &= self.feature('cat')==self.cats.index(e.scope)
        elif e.scope in tuple('CBASZ'):valid &= self.feature('q')=='CBASZ'.index(e.scope)
        if e.select:
            a=self.feature({'占格最多':'area','最高品质':'q','最高价值':'price'}[e.select])
            valid &= a==a.max(axis=1,keepdims=True)
        elif prefers_unmarked(e):
            valid[:,:b.known]=False
        if e.categories:
            from itertools import combinations
            # Approximate random categories by uniform sampling among present types.
            cat=self.feature('cat')
            costs=self.visible_cost(e,prior)[b.ids]
            mask=np.stack([cat==j for j in range(len(self.cats))])
            available=mask.any(axis=2)
            price=(mask*costs).sum(axis=2)
            rows=[];obs=[]
            for group in combinations(range(len(self.cats)),e.categories):
                ix=np.flatnonzero(available[list(group)].all(0))
                rows.append(ix);obs.append(price[list(group)][:,ix].sum(0))
            missing=np.flatnonzero(available.sum(0)<e.categories)
            rows=np.concatenate([*rows,missing])
            answer=np.concatenate([*obs,price[:,missing].sum(0)])
            return self.answers(rows,b.w[rows]/np.bincount(rows)[rows],answer)
        if not e.take:
            signal=self.visible_cost(e,prior)[b.ids]
            return self.scalar((signal*valid).sum(1))
        count=valid.sum(1)
        if e.take==1:
            # Enumerate every equally likely target, including ties for extrema.
            row,col=np.nonzero(valid)
            item=b.ids[row,col]
            weights=b.w[row]/count[row]
            categorical=set(e.fields)=={'q','shape'}
            if categorical:
                c=self.catalog
                value=(c['q'][item]*32+c['w'][item])*32+c['h'][item]
            else:value=self.visible_cost(e,prior)[item]
            missing=np.flatnonzero(count==0)
            return self.answers(np.r_[row,missing],np.r_[weights,b.w[missing]],
                                np.r_[value,np.zeros(len(missing),int)],categorical)
        # Common random numbers for offers compared on the same candidate boards.
        rng=np.random.default_rng(91313)
        scores=self.visible_cost(e,prior)[b.ids]
        k=min(e.take,valid.shape[1])
        vals=[]
        for _ in range(6):
            keys=rng.random(valid.shape,dtype=np.float32)
            keys[~valid]=2
            ix=np.argpartition(keys,k-1,axis=1)[:,:k]
            vals.append(np.take_along_axis(np.where(valid,scores,0),ix,axis=1).sum(1))
        return self.answers(np.tile(np.arange(len(b.w)),len(vals)),np.tile(b.w/len(vals),len(vals)),np.concatenate(vals))

    def score(self,e,prior):
        if e.measure and not e.take:return self.measure(e.scope,e.measure)
        return self.reveal(e,prior)

def as_batch(result,known):
    from auction.solver.live import footprint
    y,w=result.samples[:2]
    count=len(y)
    width=max(len(pos) for picks,pos in result.trace)
    ids=np.full((count,width),-1,dtype=np.int16)
    group=np.empty(count,dtype=int)
    offset=0;layouts={}
    for picks,pos in result.trace:
        key=footprint(picks[0],pos)
        index=layouts.setdefault(key,len(layouts))
        end=offset+len(picks)
        ids[offset:end,:len(pos)]=picks
        group[offset:end]=index
        offset=end
    if offset!=count:raise ValueError('Incomplete layout trace')
    if len(layouts)<8:return None
    if count>12288:
        # Bound latency for long searches. Systematic resampling preserves group mass in expectation.
        ix=np.searchsorted(np.cumsum(w),(np.arange(12288)+.5)/12288)
        ids,y,group=ids[ix],np.asarray(y)[ix],group[ix]
        w=np.full(len(ix),1/len(ix))
        if len(np.unique(group))<8:return None
    return Batch(np.asarray(y),np.asarray(w),ids,group,known,ITEMS)

def evaluate(result,known,prior,entries):
    b=as_batch(result,known)
    if b is None:return {}
    calc=Evaluate(b)
    if calc.width<=0:return {}
    out={}
    for cid,text in entries:
        effect=rule(text)
        gain,validation,coverage=calc.score(effect,prior)
        if not np.isfinite([gain,validation,coverage]).all():return {}
        out[cid]=(float(calc.width),gain,validation,coverage)
    return out

class LiveRanking:
    """Keep one task per active offer set. Never reuse an answer across traces."""
    def __init__(self):
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='clue-ranking')
        self.future=self.key=self.trace=None
        self.pending=False
    def clear(self):
        if self.future:self.future.cancel()
        self.future=self.key=self.trace=None
        self.pending=False
    def close(self):
        self.clear()
        self.pool.shutdown(wait=False,cancel_futures=True)
    def ready(self):
        return self.pending and self.future is not None and self.future.done()
    def get(self,result,known,prior,entries,live):
        if (not entries or prior is None or not result or not result.trace or result.layouts<16 or
                (not result.finished and result.draws<1024)):
            self.clear()
            return {}
        dist=result.distribution
        if (not dist or
                dist.reliability_source not in ('本盘组合推演','布局穷举·物品抽样','布局与物品穷举')):
            self.clear()
            return {}
        key=known,entries
        if self.trace is not result.trace or key!=self.key:
            self.clear()
            self.trace=result.trace;self.key=key
            self.future=self.pool.submit(evaluate,result,known,np.asarray(prior),entries)
            self.pending=True
        if live and not self.future.done():return None
        self.pending=False
        try:return self.future.result()
        except Exception:
            if not getattr(self.future,'logged',False):
                logging.exception('Cannot compare clue distributions')
                self.future.logged=True
            return {}


def order_rows(rows,metrics):
    """Return a fresh UI snapshot. No past scores or old revenue ranks survive."""
    rows=[dict(q) for q in rows]
    for q in rows:
        if not q['eligible']:continue
        if q.get('redundant'):
            q.update(rank='已覆盖',eligible=False)
            continue
        score=metrics.get(q['cid']) if metrics else None
        if score is None:
            q.update(rank='计算中' if metrics is None else '待样本',eligible=False)
            continue
        width,gain,check,coverage=score
        # A narrow interval that misses more values can be actively misleading.
        q.update(width=width,shrink=max(0,round(gain)),percent=max(0,gain/width),
                 check=check,coverage=coverage)
        if check<=0 or q['shrink']==0:
            q.update(rank='不稳' if q['shrink'] else '无改善',eligible=False)
    rows.sort(key=lambda q:(not q['eligible'],-q.get('shrink',0),q.get('cost') if q.get('cost') is not None else float('inf'),q['slot']))
    for i,q in enumerate(rows):
        if q['eligible']:
            q['rank']=('首选','次选','第三')[i]
            if i and (q['shrink'],q.get('cost'))==(rows[i-1]['shrink'],rows[i-1].get('cost')):
                q['rank']='并列'+rows[i-1]['rank'].removeprefix('并列')
    return rows

def reduction(q):
    if 'shrink' not in q:return ''
    v=q['shrink']
    label=f'{v/10000:.1f}万' if v>=10000 else str(v)
    return f"缩 {label} · {q['percent']:.1%}"
