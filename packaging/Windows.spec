# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys

project = Path(SPECPATH).parent
mac = sys.platform == 'darwin'
other = 'windows' if mac else 'macos'
a = Analysis([str(project / 'auction_calculator.py')],
             pathex=[str(project)],
             datas=[(str(project / 'assets'), 'assets')],
             excludes=['auction.platforms.' + other, 'matplotlib', 'scipy',
                       'PIL', 'rapidocr_onnxruntime', 'quickjs'])
pyz = PYZ(a.pure)
binaries = [r for r in a.binaries if not Path(r[0]).name.lower().startswith('opencv_videoio_ffmpeg')]

if mac:
    raise RuntimeError('Use Ladder.spec for macOS')

def build_exe(scripts, name):
    return EXE(pyz, scripts, binaries, a.datas, [], name=name, console=False, upx=False)

exe = build_exe(a.scripts, '拍卖计算器')
hook = ('compat_capture', str(project / 'auction/platforms/windows/compat_capture.py'), 'PYSOURCE')
compat = build_exe([*a.scripts[:-1], hook, a.scripts[-1]], '拍卖计算器-兼容版')
