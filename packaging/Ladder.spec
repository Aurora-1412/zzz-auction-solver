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
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='AuctionLadder',
              console=False, upx=False)
    dist = COLLECT(exe, binaries, a.datas, name='AuctionLadder', upx=False)
    app = BUNDLE(dist, name='AuctionLadder.app',
                 bundle_identifier='io.github.aurora1412.auctionladder',
                 info_plist={'NSHighResolutionCapable': True,
                             'LSMinimumSystemVersion': '14.0',
                             'CFBundleShortVersionString': '9.7.6',
                             'NSScreenCaptureUsageDescription': '读取指定窗口的拍卖盘面与线索，在本地估价。'})
else:
    exe = EXE(pyz, a.scripts, binaries, a.datas, [], name='AuctionLadder',
              console=False, upx=False)
