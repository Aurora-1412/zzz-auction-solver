import ctypes


def prepare_desktop(title):
    u = ctypes.windll.user32
    try:
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass
    ctypes.windll.kernel32.CreateMutexW(None, False, 'Local\\ZZZOwnAuctionCalculator-Ladder-v1')
    if ctypes.windll.kernel32.GetLastError() == 183:
        window = u.FindWindowW(None, title)
        if window:
            u.ShowWindow(window, 9)
            u.SetForegroundWindow(window)
        return False
    return True
