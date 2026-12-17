"""Rotate only the calculator's own PNGs after a new receipt has been saved."""
import json
import re
import stat
from pathlib import Path
import cv2

GAME=re.compile(r'[0-9]{8}-[0-9]{6}-[0-9]{6,7}')
FRAME=re.compile(r'(?:结算|揭晓前|补存-第2回合-线索购买|[0-9]{3,}-[0-9]{2}-(?:线索购买|线索拍卖|公共线索|线索记录|表格|藏品详情|查看盘面|最终拍卖|竞拍界面|抢拍公示))\.png')
CROP=re.compile(r'[a-f0-9]{24}\.png')

def regular(path,kind):
    try:s=path.lstat()
    except FileNotFoundError:return False
    return kind(s.st_mode) and not (getattr(s,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT)

def directory(path):
    return regular(path,stat.S_ISDIR) and all(not p.is_symlink() and not p.is_junction() for p in path.parents)

def receipt(folder):
    try:
        p=folder/'gt.json'
        return (regular(p,stat.S_ISREG) and regular(folder/'结算.png',stat.S_ISREG)
                and (folder/'结算.png').stat().st_size>0 and int(json.loads(p.read_text('utf8'))['total'])>0)
    except (ValueError,KeyError,OSError,TypeError):return False

def outdated(root):
    root=Path(root)
    if not directory(root):return
    games=sorted((f for f in root.iterdir() if GAME.fullmatch(f.name) and directory(f)),reverse=True)
    keep=next((g for g in games if receipt(g)),None)
    if keep is None:return
    for folder in games:
        if folder.name>=keep.name:continue
        for base,pattern in ((folder,FRAME),(folder/'线索图',CROP)):
            if not directory(base):continue
            for p in base.iterdir():
                if pattern.fullmatch(p.name) and regular(p,stat.S_ISREG) and p.resolve().is_relative_to(root.resolve()):
                    yield p

def prune(root):
    for path in outdated(root):
        path.unlink(missing_ok=True)
    # Only discard receipts created in review-only mode after a newer
    # screenshot has landed. Legacy folders and confirmed GT are never purged.
    root=Path(root)
    if not directory(root):return
    games=sorted((p for p in root.iterdir() if GAME.fullmatch(p.name) and directory(p)), reverse=True)
    keep=next((p for p in games if receipt(p)),None)
    if keep is None:return
    for folder in games:
        if folder.name>=keep.name:continue
        path=folder/'gt.json'
        if not regular(path,stat.S_ISREG) or list(folder.iterdir())!=[path]:continue
        try:
            record=json.loads(path.read_text('utf8'))
        except (OSError,ValueError):continue
        if (isinstance(record,dict) and record.get('review_only') is True
                and record.get('confirmed') is False
                and set(record)=={'total','entry','confirmed','review_only'}):
            path.unlink(missing_ok=True)
            try:folder.rmdir()
            except OSError:pass

def encoded(im):
    ok,buf=cv2.imencode('.png',im,[cv2.IMWRITE_PNG_COMPRESSION,2])
    if not ok:raise OSError('截图编码失败')
    return buf.tobytes()

def put(path,data):
    if not directory(path.parent):raise OSError('截图路径异常')
    temp=path.with_suffix('.png.part')
    with temp.open('xb') as f:f.write(data)
    temp.replace(path)

class Pending:
    """One per-game buffer on the serial archive worker. No unfinished PNGs on disk."""
    def __init__(self):
        self.images={}
        self.size=0
        self.before=None
        self.closed=False

    def remember(self,key,image):
        if self.closed:return None
        if key not in self.images:
            if self.size>=24*1024**2:return None
            data=encoded(image)
            if self.size+len(data)>24*1024**2:return None
            self.images[key]=data
            self.size+=len(data)
        return '线索图/'+key+'.png'

    def finish(self,folder,image):
        if self.closed or image is None:return
        self.closed=True
        if not directory(folder):raise OSError('对局路径异常')
        from auction.history import quota as quota94
        # Pending crops are capped at 24 MiB. Both full frames are normalized
        # before capture. Reserve worst-case encoded size and allocation units.
        full=sum(im.nbytes for im in (self.before,image) if im is not None)
        quota94.reserve(folder.parent,self.size+full*2+1_000_000,quota94.TOTAL_LIMIT)
        if self.images:
            sub=folder/'线索图'
            sub.mkdir(exist_ok=True)
            for key,data in self.images.items():put(sub/(key+'.png'),data)
        if self.before is not None:put(folder/'揭晓前.png',encoded(self.before))
        put(folder/'结算.png',encoded(image))
        self.images.clear()
        self.before=None
        self.size=0
        prune(folder.parent)
