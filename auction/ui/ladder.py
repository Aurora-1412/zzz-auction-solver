"""Discrete weighted price ladder and per-match confirmed conditions."""
import numpy as np
from auction.ui.theme import UI

def curve(values, weights):
    """Each threshold is an observed total. Preserve atoms and include ties."""
    x=np.asarray(values,dtype=float).ravel()
    w=np.asarray(weights,dtype=float).ravel()
    ok=np.isfinite(x)&np.isfinite(w)&(x>=0)&(w>0)
    if not ok.any():return None
    x=np.rint(x[ok]).astype(np.int64)
    w=w[ok]
    order=np.argsort(x,kind="stable")
    x,w=x[order],w[order]
    starts=np.r_[0,1+np.flatnonzero(x[1:]!=x[:-1])]
    x=x[starts]
    mass=np.add.reduceat(w,starts)
    mass/=mass.sum()
    return x,np.minimum(1.,np.cumsum(mass[::-1])[::-1])

def select(curve):
    if curve is None:return ()
    x,survival=curve
    cdf=np.r_[1.-survival[1:],1.]
    ids=np.arange(len(x)) if len(x)<=7 else np.unique(np.searchsorted(cdf,[.05,.15,.30,.50,.70,.85,.95]))
    return tuple((int(x[i]),float(min(1.,survival[i]))) for i in ids)

def pct(p):
    if 0<p<.0005:return '<0.1%'
    if .9995<p<1-1e-12:return '>99.9%'
    return f'{p:.1%}'

def red_mix(steps,values,mass,reds):
    """Weighted P(Z count = n | total >= threshold), including exact ties."""
    totals=np.rint(np.asarray(values))
    counts=np.asarray(reds,dtype=int)
    weights=np.asarray(mass,dtype=float)
    valid=np.isfinite(totals)&np.isfinite(weights)&(weights>0)&(totals>=0)
    result=[]
    for threshold,_ in steps:
        keep=valid & (totals>=threshold)
        w=np.bincount(counts[keep],weights=weights[keep])
        if not w.size or not w.sum():return ()
        result.append(tuple((n,float(p)) for n,p in enumerate(w/w.sum()) if p>0))
    return tuple(result)

def rows(steps,short=False,mix=(),detail=False):
    lines=[]
    for i,(v,p) in enumerate(steps):
        line=f'{v:,}   {pct(p)}' if short else f'≥ {v:,}　{pct(p)}'
        if mix:
            cases=mix[i] if detail else [max(mix[i],key=lambda pair:pair[1])]
            line+='   '+'  '.join(f'{n}红 {pct(q)}' for n,q in cases)
        lines.append(line)
    return chr(10).join(lines)

def confirm_bought(frame,stats):
    verified=list(frame.get('verified_stats') or ())
    texts={o.get('text','') for o in frame.get('offers',()) if o.get('obtained')}
    for f in stats:
        a,v=f['scope'],str(f['value'])
        if f.get('owner')=='1P' and f['kind']=='件数' and a in tuple('CBASZ') and v.isdecimal() and int(v)<=144 and 'upper' not in f:
            if f'所有{a}级藏品的总数量为{v}件。' in texts and f not in verified:verified.append(f)
    return verified

def describe(key,lo,hi):
    a,b=key.split('/')
    if b=='最高品质' and lo==hi and 0<=lo<=4:return '最高品质 '+ 'CBASZ'[int(lo)]
    v=f'{lo:,g}' if lo%1==0 and abs(lo)<100000 else f'{lo:,.2f}'.rstrip('0').rstrip('.')
    if lo!=hi:v+=f'～{hi:,}'
    if b in ('件数','占格'):return a+v+('件' if b=='件数' else '格')
    return a+' '+b+' '+v

def active_facts(facts,locks):
    locked={a+'/'+b for a,b,_ in locks}
    rows=[('锁' if k in locked else '')+describe(k,lo,hi) for k,lo,hi in facts]
    if not rows:return ''
    return '已用 '+'  '.join(rows[:4])+(f'  等{len(rows)}条 · 见条件' if len(rows)>4 else '')

def audit(state,direct,locks,frame):
    from auction.solver.model import with_outlines
    facts=list(with_outlines(state.facts,state.space))
    if state.space and state.space.covered_count is not None:
        n=state.space.covered_count
        facts.append(('全部/件数',n,n))
    def item(f):
        return f['scope']+'/'+f['kind'],float(f['value']),float(f.get('upper',f['value']))
    def applied(f):
        k,l,h=item(f)
        return any(k==key and lo>=l and hi<=h for key,lo,hi in facts)
    locked={a+'/'+b for a,b,_ in locks}
    sources={item(f)[0]:f.get('record_source') or f.get('source') or f.get('owner','识别') for f in direct}
    missing=[describe(*item(f)) for f in direct if not applied(f)]
    pending=[describe(*item(f)) for f in frame.get('stats',()) if item(f)[0] not in locked and not applied(f)]
    pending.extend('文字未核实 '+txt[:36] for txt in frame.get('unparsed8',()))
    lines=['未纳入  '+x for x in missing]+['待确认  '+x for x in pending]
    for k,l,h in facts:
        origin='锁定' if k in locked else sources.get(k,'推导')
        lines.append(f'{origin}    '+describe(k,l,h))
    tiles=state.tiles
    lines.append(f'盘面    标记 {len(tiles)}    定形 {sum(bool(t[0]) for t in tiles)}    品质 {sum(bool(t[2]) for t in tiles)}    品类 {sum(bool(t[3]) for t in tiles)}')
    return tuple(lines),missing,pending

def ess_text(value):
    return f'当前 ESS {value:,.1f}' if value>0 else ''


def suppression_reason(dist):
    # The fallback enumerates examples without a probability law.
    if dist.reliability_source=='可行摆放粗估':return '仅找到可行摆法，无法估计概率'
    return ''


def sample_span(samples,source):
    if samples is None or source not in ('布局穷举·物品抽样','本盘组合推演'):return ''
    x,w=samples[:2]
    x=np.asarray(x);w=np.asarray(w)
    good=x[np.isfinite(x)&np.isfinite(w)&(w>0)]
    if not good.size:return ''
    lo,hi=int(good.min()),int(good.max())
    shown=f'{lo:,}～{hi:,}' if lo!=hi else f'{lo:,}'
    return f'已找到的总价示例 {shown}（非上下限）'


def suppress(dist,layouts):
    return bool(suppression_reason(dist))


def merge(facts,locks):
    keys={(a,b) for a,b,_ in locks}
    out=[f for f in facts if (f['scope'],f['kind']) not in keys]
    return out+[dict(scope=a,kind=b,value=v,source='手动锁定',owner='1P') for a,b,v in locks]

def parse(text,scopes):
    import re
    pins=[]
    for line in text.splitlines():
        if not line.strip():continue
        parts=line.replace(',','').replace('，','').split()
        if len(parts)!=3:raise ValueError('每行填 范围 项目 数值，用空格分开')
        a,b,v=parts
        if a not in scopes:raise ValueError('未知范围 '+a)
        if b not in ('件数','占格','单件均价','每格均价','总价') and not (a=='全部' and b in ('占格最多单价','最高品质单价','最高品质单件占格','占格最多单件占格','最高品质')):
            raise ValueError('不支持的项目 '+b)
        if b=='最高品质':
            if v in tuple('CBASZ'):v=str('CBASZ'.index(v))
            if v not in tuple('01234'):raise ValueError('最高品质填 C、B、A、S 或 Z')
        if not re.fullmatch(r'[0-9]{1,9}(?:[.][0-9]{1,2})?',v):raise ValueError('请填非负数字，单位为币')
        if '均价' not in b and '.' in v:raise ValueError('只有均价可填小数')
        if b in ('件数','占格','最高品质单件占格') and int(v)>144:raise ValueError('件数或格数超过上限')
        if b in ('最高品质单件占格','占格最多单件占格') and int(v) not in (1,2,4,6,9,12):raise ValueError('单件面积不在图鉴内')
        if (a,b,v) in pins:continue
        if any((a,b)==t[:2] for t in pins) and b not in ('占格最多单价','最高品质单价','最高品质单件占格'):
            raise ValueError('同一项目重复，请保留一个值')
        pins.append((a,b,v))
    return tuple(sorted(pins))

def editor(parent,calc,scopes):
    import tkinter as tk
    win=tk.Toplevel(parent)
    win.title('本局条件 · 手动值优先，换局清空')
    win.attributes('-topmost',True)
    win.resizable(False,False)
    session=calc.session
    def label(s):
        tk.Label(win,text=s,justify='left',anchor='w',font=(UI,10)).pack(fill='x',padx=12,pady=4)
    label('求解条件 · 实时更新    可滚动查看全部')
    pane=tk.Frame(win);pane.pack(fill='x',padx=12)
    conditions=tk.Listbox(pane,width=62,height=5,font=(UI,10))
    scroll=tk.Scrollbar(pane,command=conditions.yview)
    scroll.pack(side='right',fill='y');conditions.pack(side='left',expand=True,fill='x')
    conditions.configure(yscrollcommand=scroll.set)
    previous=None
    def refresh():
        nonlocal previous
        lines=getattr(calc,'conditions8',()) or ('等待有效盘面',)
        if lines!=previous:
            previous=lines
            conditions.delete(0,'end')
            for line in lines:
                conditions.insert('end',line)
                if line.startswith(('待确认','未纳入','冲突')):conditions.itemconfig('end',fg='#ac3300')
        win.after(200,refresh)
    refresh()
    label('自动记忆（打开窗口时的快照）')
    box=tk.Listbox(win,width=62,height=5,font=(UI,10))
    box.pack(padx=12)
    readable=[]
    for f in calc.auto_snapshot:
        a,b,v=f['scope'],f['kind'],str(f['value'])
        high=str(f.get('upper',v))
        box.insert('end',f'{a}  {b}   {v}'+('～'+high if v!=high else '')+'    '+f.get('source','自动'))
        readable.append(f'{a} {b} {v}' if high==v else '')
    label('双击自动记录可复制到下方。每行一个锁定条件，数值以币为单位。\n例如  A 件数 13    或    A 占格 19    或    收藏纪念 单件均价 480000\n可用项目有件数、占格、总价、单件均价、每格均价、全部 占格最多单价。\n还可输入 全部 最高品质 S 或 全部 占格最多单件占格 12。')
    edit=tk.Text(win,width=54,height=5,font=(UI,11))
    edit.pack(padx=12)
    edit.insert('1.0',''.join(' '.join(t)+'\n' for t in calc.locks))
    row=tk.Frame(win);row.pack(fill='x',padx=12,pady=4)
    grade=tk.StringVar(value='A')
    tk.OptionMenu(row,grade,'C','B','A','S','Z').pack(side='left')
    tk.Label(row,text='级件数').pack(side='left')
    count=tk.Entry(row,width=6);count.pack(side='left')
    def pin_count():
        n=count.get().strip()
        if not n.isdecimal() or len(n)>3 or int(n)>144:
            msg.set('请输入 0～144 件');return
        lines=[t for t in edit.get('1.0','end').splitlines() if t.split()[:2]!=[grade.get(),'件数']]
        lines.append(f'{grade.get()} 件数 {int(n)}')
        edit.delete('1.0','end');edit.insert('1.0',chr(10).join(lines))
        save()
    tk.Button(row,text='锁定件数并应用',command=pin_count).pack(side='left',padx=6)
    count.bind('<Return>',lambda e:pin_count())
    msg=tk.StringVar(value='删除对应行并应用即可解锁。手动条件会替换同项自动读数。')
    def copy(e):
        if not box.curselection():return
        line=readable[box.curselection()[0]]
        if line:edit.insert('end','\n'+line+'\n')
        else:msg.set('范围值不可直接锁成单值。')
    box.bind('<Double-1>',copy)
    tk.Label(win,textvariable=msg,fg='#995000').pack(pady=5)
    def save():
        if session is not calc.session:msg.set('已换局，请重新打开');return
        try:pins=parse(edit.get('1.0','end'),scopes)
        except ValueError as e:msg.set(str(e));return
        calc.locks=pins
        calc.settings_edit.set()
        win.destroy()
    tk.Button(win,text='应用到本局',command=save).pack(side='right',padx=12,pady=10)
    tk.Button(win,text='清空输入',command=lambda:edit.delete('1.0','end')).pack(side='left',padx=12)
    win.grab_set()

def chance(data,price):
    x,y=data
    i=int(np.searchsorted(x,price,side='left'))
    return 0. if i>=len(x) else float(y[i])

def cap(data,p,cost,opening=0,step=1,wallet=None):
    """Highest nonnegative price on the bid grid with P(value>=price+cost)>=p."""
    if not 0<p<=1 or step<=0:raise ValueError
    x,y=data
    count=int(np.count_nonzero(y>=p-1e-12))
    if not count:return None
    top=int(x[count-1])-cost
    if wallet is not None:top=min(top,wallet)
    if top<opening:return None
    return opening+((top-opening)//step)*step

def risk_stats(data,total,mean=None):
    x,y=data
    weights=-np.diff(np.r_[y,0.])
    i=int(x.searchsorted(total))
    loss=float(weights[:i].sum())
    severity=float((total-x[:i])@weights[:i]/loss) if loss>0 else 0.
    if mean is None:mean=float(x@weights)
    return loss,round(mean-total),round(severity)

def ceilings(data,cost,opening=0,step=1,start=0,wallet=None):
    lines=[]
    for p in (.85,.70,.50):
        v=cap(data,p,cost,opening,step,wallet)
        txt=f'{v:,}' if v is not None and v>=start else '无'
        lines.append(f'{p:.0%} {txt}')
    return '   '.join(lines)

def bids(data,entry,final,spent,wallet):
    from auction.clues.policy import price_grid
    if spent is None or entry not in (50000,100000):return '终拍阶梯 · 等待确认场次和本局投入'
    if data is None:return '终拍阶梯 · 等待符合条件的组合'
    if (final.get('step') or 1)<0:return '终拍阶梯 · 等待核对档位'
    try:opening,step=price_grid(final,entry)
    except (KeyError,ValueError):return '终拍阶梯 · 等待核对出价步长'
    high=final.get('highest') or 0
    if step<=0 or (high and final.get('preview') and (high-final['preview'])%step):return '终拍阶梯 · 等待核对档位'
    costs=entry+spent
    start=max(opening,high+step if high else opening)
    ticks={start}
    for v,p in select(data):
        ticks.add(opening+((v-costs-opening)//step)*step)
    valid=sorted(t for t in ticks if t>=start and (wallet is None or t<=wallet))
    if not valid:return '余额不足以继续加价'
    if len(valid)>5:valid=[valid[i] for i in np.rint(np.linspace(0,len(valid)-1,5)).astype(int)]
    limits=ceilings(data,costs,opening,step,start,wallet)
    return f'回本概率对应最高报价（无可用档标为无）\n{limits}\n出价 · 覆盖报价及投入的模型概率（成本 {costs:,}）\n'+'\n'.join(f'{t:,}    {pct(chance(data,t+costs))}' for t in valid)

def inspect_curve(root,calc):
    import tkinter as tk
    win=tk.Toplevel(root)
    win.title('本局实时阶梯 · 按报价查询')
    win.attributes('-topmost',True)
    win.configure(bg='#12202a')
    label=tk.Label(win,bg='#12202a',fg='#d3f4eb',font=(UI,11),anchor='w')
    label.pack(fill='x',padx=14,pady=8)
    chart=tk.Canvas(win,width=550,height=240,bg='#12202a',highlightthickness=0)
    chart.pack()
    bar=tk.Frame(win,bg='#12202a');bar.pack(fill='x',padx=12,pady=8)
    def field(text,init):
        tk.Label(bar,text=text,fg='white',bg='#12202a').pack(side='left')
        e=tk.Entry(bar,width=13);e.insert(0,init);e.pack(side='left',padx=5)
        return e
    bid=field('报价（币）','')
    cost=field('总费用（留空自动）','')
    auto=tk.Label(win,bg='#12202a',fg='#afc6cd',font=(UI,10))
    auto.pack(pady=(0,5))
    answer=tk.Label(win,bg='#12202a',fg='#d4ff6a',font=(UI,11))
    answer.pack(pady=(0,12))
    from tkinter import ttk
    selector=ttk.Combobox(win,state='readonly',width=44)
    selector.pack(pady=3)
    breakdown=tk.Label(win,bg='#12202a',fg='#d3f4eb',font=(UI,10),justify='left',wraplength=640)
    breakdown.pack(padx=12,pady=(0,10))
    prior=[object(),None,None]
    def update_split(*_):
        view=calc.output
        idx=selector.current()
        if idx>0 and idx<=len(view.split):
            n,q,steps=view.split[idx-1]
            text=f'只看 {n} 红 · 在这类盘面中总值达标的概率'+chr(10)+rows(steps)
        elif view.red_mix:
            text='全部样本 · 达标后各红数的占比'+chr(10)+rows(view.steps,mix=view.red_mix,detail=True)
        else:text=''
        breakdown.config(text=text)
    selector.bind('<<ComboboxSelected>>',update_split)
    def draw(force=False,editing=False):
        if not win.winfo_exists():return
        data=calc.curve if calc.output.steps and calc.output.stage!='结算' else None
        session=calc.session
        spent=session.final_expenses()
        entry=calc.output.entry
        fees=spent+entry if spent is not None and entry in (50000,100000) else None
        if prior[2] is not session:
            for e in (cost,bid):e.delete(0,'end')
            prior[2]=session
            force=True
        if force or data is not prior[0] or fees!=prior[1]:
            prior[1]=fees
            auto.config(text='')
            view=calc.output
            old=selector.get().split(' ·')[0]
            opts=['全部红数 · 综合阶梯']+[f'{n} 红 · 占全盘样本权重 {pct(q)}' for n,q,_ in view.split]
            selector['values']=opts
            selector.current(next((i for i,o in enumerate(opts) if o.split(' ·')[0]==old),0))
            if data is not None:update_split()
            else:breakdown.config(text='')
            prior[0]=data;chart.delete('all')
            if data is None:
                label.config(text='等待读取本局有效样本');answer.config(text='')
            else:
                x,y=data
                label.config(text=' · '.join(filter(None,(ess_text(view.ess),'综合曲线（万元）'))))
                left=max(0,int(x[0]-.04*max(x[-1],1)));right=max(left+1,int(x[-1]*1.04)+1)
                px=lambda v:55+475*(v-left)/(right-left)
                for i in range(5):
                    yy=16+i*46
                    chart.create_line(55,yy,530,yy,fill='#324752')
                    chart.create_text(29,yy,text=f'{100-i*25}%',fill='#afc6cd')
                    chart.create_text(55+475*i/4,221,text=f'{(left+(right-left)*i/4)/10000:.1f}',fill='#afc6cd')
                # Rasterize the curve by pixel column. Queries use every atom.
                dots=[55,16];last=16
                for k in range(476):
                    cur=16+184*(1-chance(data,left+(right-left)*k/475))
                    if cur!=last:dots.extend([55+k,last,55+k,cur]);last=cur
                chart.create_line(*dots,530,200,fill='#bbed65',width=2)
                dist=getattr(calc,'pricing9',None)
                if dist is None or dist.data is not data:dist=None
                mean=dist.mean if dist else round(float(x@(-np.diff(np.r_[y,0.]))))
                desc=f'综合均值 {mean:,}'
                if dist and dist.uniform_mean is not None:
                    desc+=f'   ·   同组等权试算 {dist.uniform_mean:,}（仅作敏感性对照）'
                auto.config(text=desc)
                try:
                    manual=cost.get().strip().replace(',','')
                    b=int(manual) if manual else fees
                    if b is None:
                        answer.config(text='费用暂未读全，请填写场费和本局投入之和（币）')
                        if not force:win.after(300,draw)
                        return
                    if not bid.get() and not editing:bid.insert(0,str(cap(data,.70,b) or 0))
                    a=int(bid.get().strip().replace(',',''))
                    if min(a,b)<0 or max(a,b)>10**10:raise ValueError
                    v=a+b
                    if left<=v<=right:chart.create_line(px(v),16,px(v),200,fill='#ffb454',dash=(4,3))
                    loss,profit,severity=risk_stats(data,v,mean)
                    src='手填' if manual else '场费及投入'
                    answer.config(text=f'综合估计 · {src} {b:,}   回本 {pct(chance(data,v))}   亏损 {pct(loss)}\n'
                        f'按此价拍下，预计净收益 {profit:+,}   若亏损，平均亏 {severity:,}\n'
                        f'回本概率对应报价上限（未取档）   {ceilings(data,b)}\n'
                        '未建模对手出价及落拍收益，概率不代表竞拍胜率')
                except ValueError:answer.config(text='报价与成本请填非负整数')
        if not force:win.after(300,draw)
    for e in (bid,cost):e.bind('<KeyRelease>',lambda e:draw(True,e.widget is bid))
    tk.Button(bar,text='重算',command=lambda:draw(True)).pack(side='right')
    prior[2]=calc.session
    draw()
