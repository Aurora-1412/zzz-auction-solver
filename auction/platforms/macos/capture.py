"""Read a single on-screen window via ScreenCaptureKit (macOS 14+).

Only the worker owns SCWindow objects. Tk sees an immutable list of names
and (PID, window ID) keys, never pixels or native handles.
"""
import os
import threading
import time

import cv2
import numpy as np

from auction.recognition.vision import normalize

TITLES = {'绝区零', '絕區零', 'zenless zone zero', 'ゼンレスゾーンゼロ'}


class WindowPicker:
    def __init__(self):
        self.choices = ()
        self.selection = None
        self.permission = False

    def choose(self, entries):
        self.choices = tuple((key, label) for key, label, _ in entries)
        selected = self.selection
        if selected is not None:
            return next((k for k, _, _ in entries if k == selected), None)
        return next((k for k, _, title in entries if title.strip().casefold() in TITLES), None)


picker = WindowPicker()


def wait_for(start, timeout=2.0):
    """Adapt a two-argument Apple completion handler on the worker, never Tk."""
    ready = threading.Event()
    result = []

    def done(value, error):
        result.append((value, error))
        ready.set()

    start(done)
    if not ready.wait(timeout):
        raise TimeoutError('ScreenCaptureKit timeout')
    value, error = result[0]
    if error is not None or value is None:
        raise RuntimeError(str(error or 'No window image'))
    return value


def bgr(image):
    import Quartz as q
    width, height = q.CGImageGetWidth(image), q.CGImageGetHeight(image)
    if width < 1 or height < 1:
        raise ValueError('Empty frame')
    # Let Core Graphics handle row padding, byte order and wide-gamut displays.
    data = bytearray(width * height * 4)
    ctx = q.CGBitmapContextCreate(data, width, height, 8, 4 * width,
                                  q.CGColorSpaceCreateWithName(q.kCGColorSpaceSRGB),
                                  q.kCGImageAlphaPremultipliedFirst | q.kCGBitmapByteOrder32Little)
    if ctx is None:
        raise RuntimeError('Cannot allocate bitmap')
    q.CGContextDrawImage(ctx, q.CGRectMake(0, 0, width, height), image)
    return cv2.cvtColor(np.frombuffer(data, np.uint8).reshape(height, width, 4),
                        cv2.COLOR_BGRA2BGR)


def capture(window):
    import ScreenCaptureKit as sc
    filt = sc.SCContentFilter.alloc().initWithDesktopIndependentWindow_(window)
    config = sc.SCStreamConfiguration.alloc().init()
    size = window.frame().size
    scale = min(float(getattr(filt, 'pointPixelScale', lambda: 1.0)()), 1920 / size.width, 1440 / size.height)
    config.setWidth_(round(size.width * scale))
    config.setHeight_(round(size.height * scale))
    config.setShowsCursor_(False)
    config.setIgnoreShadowsSingleWindow_(True)
    shot = sc.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_
    image = wait_for(lambda cb: shot(filt, config, cb))
    return normalize(bgr(image))


def check_sdk():
    """No window enumeration, permission request or screen access during CI."""
    import Quartz as q
    import ScreenCaptureKit as sc
    sc.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_
    sc.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_
    sc.SCStreamConfiguration.alloc().init().setIgnoreShadowsSingleWindow_(True)
    ctx = q.CGBitmapContextCreate(None, 2, 2, 8, 8, q.CGColorSpaceCreateWithName(q.kCGColorSpaceSRGB),
                                  q.kCGImageAlphaPremultipliedLast)
    q.CGContextSetRGBFillColor(ctx, 1, 0, 0, 1)
    q.CGContextFillRect(ctx, q.CGRectMake(0, 0, 2, 2))
    if tuple(bgr(q.CGBitmapContextCreateImage(ctx))[0, 0]) != (0, 0, 255):
        raise RuntimeError('Wrong pixel format')


class GameSource:
    def __init__(self, minimum_update_interval=75):
        self.minimum = minimum_update_interval / 1000
        self.windows = {}
        self.idle_status = '等待游戏窗口'
        self.close()
        self.set_sample_period(0)

    def find_game(self):
        import objc
        import Quartz as q
        import ScreenCaptureKit as sc
        self.windows = {}
        picker.choices = ()
        picker.permission = bool(q.CGPreflightScreenCaptureAccess())
        if not picker.permission:
            self.idle_status = '请点选窗口授权录屏'
            return None
        entries = []
        try:
            with objc.autorelease_pool():
                get = sc.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_
                content = wait_for(lambda cb: get(True, True, cb))
                for win in content.windows():
                    app = win.owningApplication()
                    if not app or app.processID() == os.getpid() or win.windowLayer() != 0:
                        continue
                    size = win.frame().size
                    if size.width < 320 or size.height < 180:
                        continue
                    key = int(app.processID()), int(win.windowID())
                    title = str(win.title() or '')
                    label = f'{app.applicationName()} · {title[:48]}  (#{key[1]})'
                    entries.append((key, label, title))
                    self.windows[key] = win
        except Exception:
            self.idle_status = '窗口列表读取失败，请检查录屏权限'
            return None
        self.idle_status = '等待所选窗口' if picker.selection else '等待游戏，可选窗口'
        key = picker.choose(entries)
        if key == self.window:
            self.selection = picker.selection
        return key

    def minimized(self, key):
        return key not in self.windows

    def attach(self, key):
        self.close()
        self.window = key
        self.control = True

    def set_sample_period(self, period):
        self.period = max(self.minimum, period)

    def read(self):
        import objc
        if picker.selection != self.selection or self.window not in self.windows:
            self.error = '等待窗口切换'
            return None, 0
        if time.monotonic() >= self.next_frame:
            self.next_frame = time.monotonic() + self.period
            try:
                with objc.autorelease_pool():
                    self.image = capture(self.windows[self.window])
                self.stamp = time.monotonic()
                self.error = ''
            except Exception:
                self.error = '读取失败，请检查窗口和录屏权限'
                self.next_frame = time.monotonic() + .5
                self.image = None
        return self.image, self.stamp

    def close(self):
        self.selection = picker.selection
        self.control = False
        self.window = self.image = None
        self.stamp = self.next_frame = 0
        self.error = ''
