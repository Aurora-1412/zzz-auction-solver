"""Local-only game snapshots, trace viewer and opt-in room calibration."""
import json
import os
import logging
from auction.history import quota as quota94
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from auction.history import screenshots as shot_history
from auction.solver.space import ITEMS
from auction.paths import user_folder,open_folder
ROOT=user_folder()/'对局'
POOL=ThreadPoolExecutor(max_workers=1,thread_name_prefix='local-trace')
GR='CBASZ'
def dump(path,obj):
    tmp=path.with_suffix('.part')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,default=lambda v:v.item() if isinstance(v,np.generic) else str(v)),encoding='utf8')
    tmp.replace(path)

def confirmed(entry):
    counts=np.zeros(5);n=0
    for path in ROOT.glob('*/gt.json'):
        try:
            rec=json.loads(path.read_text('utf8'))
            if rec['entry']!=entry or not rec.get('confirmed'):continue
            c=np.array(rec['counts'])
            if c.shape==(5,) and (c>=0).all() and 0<c.sum()<=144:counts+=c;n+=1
        except (ValueError,KeyError,OSError,TypeError):continue
    return n,counts

def adjust(weights,entry):
    if entry not in (50000,100000):return weights
    n,counts=confirmed(entry)
    if not n:return weights
    ids=np.array([GR.index(a['q']) for a in ITEMS])
    prior=np.bincount(ids,weights=weights)/weights.sum()
    post=(1000*prior+counts)/(1000+counts.sum())
    return weights*(post/prior)[ids]

def save(folder,key,r,info,image):
    folder.mkdir(exist_ok=True,parents=True)
    n=r.draws
    width=max(len(p) for _,p in r.trace)
    # Bound temporary allocation even for a large exact convolution.
    if n*(4*width+32)>32_000_000:raise OSError('单轮样本过大，略过明细')
    quota94.reserve(folder.parent if folder.parent==ROOT else folder,n*(4*width+32)+500_000,quota94.TRACE_LIMIT)
    ids=np.full((n,width),-1,np.int16)
    positions=np.full((n,width),-1,np.int16)
    batches=np.empty(n,np.int32)
    offset=0
    for j,(picks,spots) in enumerate(r.trace):
        section=slice(offset,offset+len(picks))
        ids[section,:len(spots)]=picks
        positions[section,:len(spots)]=spots
        batches[section]=j;offset+=len(picks)
    assert offset==n
    d=r.distribution
    from auction.ui import ladder
    meta=dict(info,suppressed=ladder.suppress(d,r.layouts),source=d.reliability_source,ess=d.ess,layout_ess=d.layout_ess,steps=d.steps,split=d.split,red_mix=d.red_mix)
    tmp=folder/(key+'.tmp.npz')
    np.savez_compressed(tmp,values=r.samples[0],weights=r.samples[1],reds=r.reds,ids=ids,positions=positions,layout=batches,
                        metadata=json.dumps(meta,ensure_ascii=False,default=lambda v:v.item() if isinstance(v,np.generic) else str(v)))
    tmp.replace(folder/(key+'.npz'))
    if not (folder/'items.json').exists():dump(folder/'items.json',ITEMS)


class Archive:
    def __init__(self):
        self.collect=(ROOT.parent/'保存详细记录').is_file()
        self.queue=[];self.reset()

    def set_collect(self, enabled):
        flag=ROOT.parent/'保存详细记录'
        if enabled:
            flag.parent.mkdir(parents=True,exist_ok=True)
            flag.touch()
        else:
            flag.unlink(missing_ok=True)
        self.collect=enabled
        self.last_key=None
        self.error=''

    def reset(self):
        self.error=''
        self.error_source=None
        self.pending=shot_history.Pending()
        self.captured=set()
        self.event_no=0;self.last_key=None;self.last_thumb=None;self.last_turn=0
        self.folder=None;self.last=None;self.settled=False;self.entry=0;self.seq=0;self.job=None;self.last_stage=''
    def submit(self,fn,*args):
        generation=self.pending
        def task():
            try:fn(*args)
            except Exception as e:
                logging.exception('trace')
                if self.pending is generation:
                    self.error_source=fn
                    self.error='存档异常 '+str(e)[:45]
            else:
                if self.pending is generation and self.error_source is fn:
                    self.error=''
                    self.error_source=None
        return POOL.submit(task)
    def begin(self):
        if self.folder is None or self.settled:
            self.reset()
            self.folder=ROOT/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    def record(self,stage,r,job):
        self.begin()
        if not self.collect:return
        if self.job is not job or self.last_stage!=stage:
            self.seq+=1;self.job=job;self.last_stage=stage
        key=f"{self.seq:03d}-{job.info['turn']:02d}-{stage}"
        if self.last==(key,id(r.samples)):return
        self.last=(key,id(r.samples));self.entry=job.info['entry']
        # Bound outstanding full trace references behind a slow disk.
        if len(self.queue)>=2:
            self.queue=[f for f in self.queue if not f.done()]
            if len(self.queue)>=2:
                self.queue[-1].cancel()
                self.queue.pop()
        self.queue.append(self.submit(save,self.folder,key,r,dict(job.info),None))
    def frame(self,stage,image):
        if image is None or self.settled:return
        self.begin()
        if stage=='揭晓前':self.pending.before=image
    def settle(self,total,entry,image):
        # A receipt can stay on screen across restarts. Never create a new game
        # from a receipt alone or rotate the last game's screenshots for it.
        if self.folder is None or self.settled or not total:return
        self.settled=True
        review_only=not self.collect
        def write(folder,room,pending):
            folder.mkdir(exist_ok=True,parents=True)
            quota94.reserve(folder.parent,16384,quota94.TOTAL_LIMIT)
            dump(folder/'gt.json',dict(total=int(total),entry=room,confirmed=False,review_only=review_only))
            pending.finish(folder,image)
        self.submit(write,self.folder,entry or self.entry,self.pending)

def describe(path,threshold=0):
    items=json.loads((path.parent/'items.json').read_text('utf8'))
    with np.load(path,allow_pickle=False) as z:
        v,w,reds,ids,pos=[z[k] for k in ('values','weights','reds','ids','positions')]
        meta=json.loads(str(z['metadata']))
    ok=v>=threshold
    text=[f"{meta['source']}  {len(v):,} 样本  当前 ESS {meta['ess']:,.1f}  ≥ {threshold:,} 占 {w[ok].sum():.2%}",
          str(meta['facts']),'各红数的条件阶梯（价格 / 达标概率）']
    if 'publish_ms' in meta:
        text.append(f"首次推演 {meta['first_ms']} ms · 本次 {meta['publish_ms']} ms · 复核保留 {meta.get('retained',0)} 条")
    if meta.get('representative_trace'):text.append('价格卷积已合并等价结果，明细仅展示每组的一种摆法。')
    for n,q,steps in meta['split']:
        text.append(f'{n}红 占 {q:.1%}  '+'  '.join(f'{a:,}/{p:.1%}' for a,p in steps))
    suppressed=meta['source']=='可行摆放粗估'
    if suppressed:text=['仅供排查 · 可行摆放没有概率权重',str(meta['facts'])]
    actual=path.parent/'gt.json'
    if actual.exists() and not suppressed:
        gt=json.loads(actual.read_text('utf8'))['total']
        text.append(f'结算 {gt:,} · 预测总价严格低于实价的权重 {w[v<gt].sum():.2%}')
        text.append('  '.join(f'{a:,} {p:.1%} '+('命中' if gt>=a else '未达') for a,p in meta['steps']))
    for j in np.argsort(-v)[:20]:
        if not ok[j]:break
        text.append(f'\n样本 {j}  {int(v[j]):,}  {reds[j]}红  权重 {w[j]:.5%}')
        for i,s in sorted(zip(ids[j],pos[j]),key=lambda t:items[t[0]]['price'],reverse=True):
            if i<0:continue
            a=items[i]
            text.append(f"{s//12+1}行{s%12+1}列 {a['w']}×{a['h']}  {a['q']} {a['name']}  {a['price']:,}")
    return '\n'.join(text)

def viewer(root,archive=None):
    import tkinter as tk
    from tkinter import ttk,messagebox
    win=tk.Toplevel(root);win.title('对局复盘 · 本地 GT 校准');win.attributes('-topmost',True)
    ROOT.mkdir(exist_ok=True,parents=True)
    top=tk.Frame(win);top.pack(fill='x')
    if archive:
        panel=tk.Frame(win);panel.pack(fill='x')
        enabled=tk.BooleanVar(value=archive.collect)
        def change_capture():
            try:archive.set_collect(enabled.get())
            except OSError as exc:
                enabled.set(archive.collect)
                messagebox.showerror('保存设置失败',str(exc),parent=win)
        tk.Checkbutton(panel,text='保存详细记录（本地保留多局线索和模拟明细）',variable=enabled,command=change_capture).pack(side='left')
        status=tk.Label(panel,fg='#915014');status.pack(side='left')
        def report():
            note=f'当前对局已记录 {archive.event_no} 个画面事件' if archive.collect else '仅保留上局复盘和截图'
            status.configure(text=archive.error or note)
            win.after(500,report)
        report()
    folders=sorted([p.name for p in ROOT.iterdir() if p.is_dir()],reverse=True)
    games=ttk.Combobox(top,values=folders,state='readonly',width=25);games.pack(side='left')
    files=ttk.Combobox(top,state='readonly',width=21);files.pack(side='left')
    price=tk.Entry(top,width=10);price.pack(side='left');price.insert(0,'0')
    msg=tk.StringVar();tk.Label(win,textvariable=msg).pack()
    line=tk.Frame(win);line.pack()
    tk.Label(line,text='核对结算后输入件数  绿 蓝 紫 金 红').pack(side='left')
    counts=tk.Entry(line,width=18);counts.pack(side='left')
    out=tk.Text(win,width=96,height=27,wrap='word');out.pack(fill='both',expand=True)
    def show(*_):
        out.delete('1.0','end')
        if files.get():
            try:out.insert('end',describe(ROOT/games.get()/files.get(),int(price.get().replace(',',''))))
            except Exception as e:out.insert('end',str(e))
    def load(*_):
        folder=ROOT/games.get()
        opts=sorted(folder.glob('*.npz'),key=lambda p:p.stat().st_mtime,reverse=True)
        files['values']=[p.name for p in opts];files.set(opts[0].name if opts else '')
        counts.delete(0,'end')
        msg.set('本局尚无已确认的结算金额')
        if (folder/'gt.json').exists():
            r=json.loads((folder/'gt.json').read_text('utf8'))
            counts.insert(0,' '.join(map(str,r.get('counts',[]))))
            n,_=confirmed(r['entry'])
            msg.set(f"总价 {r['total']:,}   入场 {r['entry']:,}   本场已校准 {n} 局   "+('已纳入' if r.get('confirmed') else '未纳入'))
        show()
    def apply(flag):
        path=ROOT/games.get()/'gt.json'
        if not path.exists():return
        rec=json.loads(path.read_text('utf8'))
        if flag:
            try:
                nums=list(map(int,counts.get().split()))
                if len(nums)!=5 or min(nums)<0 or not 0<sum(nums)<=144 or rec['entry'] not in (50000,100000):raise ValueError
            except ValueError:return messagebox.showerror('无法校准','请核对场次和五个非负整数，以空格分隔',parent=win)
            rec['counts']=nums
            rec['review_only']=False
        rec['confirmed']=flag;dump(path,rec);load()
    tk.Button(top,text='查高价样本',command=show).pack(side='left')
    tk.Button(top,text='打开目录',command=lambda:open_folder(ROOT/games.get())).pack(side='left')
    tk.Button(line,text='确认校准',command=lambda:apply(True)).pack(side='left')
    tk.Button(line,text='撤销本局',command=lambda:apply(False)).pack(side='left')
    games.bind('<<ComboboxSelected>>',load);files.bind('<<ComboboxSelected>>',show)
    if folders:games.current(0);load()
