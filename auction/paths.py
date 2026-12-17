"""Shared paths for source checkouts and PyInstaller builds."""
import os
import subprocess
import sys
from pathlib import Path

ASSETS = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1])) / 'assets'
MODELS = ASSETS / 'models'
CATALOG = ASSETS / 'data' / 'auction-data-3.4.json'


def user_folder():
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'AuctionLadder'
    if sys.platform == 'win32':
        return Path(os.environ['LOCALAPPDATA']) / '拍卖计算器阶梯版'
    return Path.home() / '.local' / 'share' / 'AuctionLadder'


def open_folder(path):
    if sys.platform == 'win32':
        os.startfile(path)
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', str(path)])
    else:
        raise RuntimeError('Unsupported desktop platform')
