"""The serial archive worker checks budgets before writing its private files."""
import os,stat,sys
from pathlib import Path

def usage(root):
    size=0
    with os.scandir(root) as entries:
        for entry in entries:
            try:
                s=entry.stat(follow_symlinks=False)
                if getattr(s,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:continue
                if stat.S_ISDIR(s.st_mode):size+=usage(entry.path)
                elif stat.S_ISREG(s.st_mode):size+=((s.st_size+4095)//4096)*4096
            except FileNotFoundError:continue
    return size

def limits(installed):
    # Decimal bytes. Reserve space for settings and temporary replay files.
    total = max(0, min(800_000_000, 980_000_000 - installed))
    return max(0, total - 100_000_000), max(0, total - 55_000_000), total


def installed_bytes():
    if sys.platform == 'win32':
        folder = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'AuctionPriceSolver'
        if folder.is_dir() and not folder.is_symlink() and not folder.is_junction():
            size = usage(folder)
            if getattr(sys, 'frozen', False) and not Path(sys.executable).is_relative_to(folder):
                size += Path(sys.executable).stat().st_size
            return size
        if getattr(sys, 'frozen', False):
            return Path(sys.executable).stat().st_size
    if sys.platform == 'darwin' and getattr(sys, 'frozen', False):
        app = Path(sys.executable).resolve().parents[2]
        if app.suffix == '.app':
            return usage(app)
    return 0


try:
    TRACE_LIMIT,LOG_LIMIT,TOTAL_LIMIT = limits(installed_bytes())
except OSError:
    # A locked program directory should not prevent launching the calculator.
    TRACE_LIMIT,LOG_LIMIT,TOTAL_LIMIT = limits(700_000_000)


def reserve(root,amount,limit):
    if usage(root)+amount+4096>limit:
        label = {TRACE_LIMIT:'模拟明细',LOG_LIMIT:'线索日志',TOTAL_LIMIT:'结算存档'}.get(limit,'存档')
        raise OSError(f'{label}额度已满（{limit/1e6:.0f} MB），暂停此类写入')
