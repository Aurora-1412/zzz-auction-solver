"""Native macOS window selection with the shared Tk calculator panel."""
import json
from tkinter import messagebox, ttk
import tkinter as tk

from auction.paths import user_folder
from .capture import picker

_lock = None


def prepare_desktop(title):
    import fcntl
    import platform
    global _lock
    if int(platform.mac_ver()[0].split('.')[0]) < 14:
        messagebox.showerror(title, '需要 macOS 14 或更高版本。')
        return False
    folder = user_folder()
    folder.mkdir(parents=True, exist_ok=True)
    _lock = (folder / '.lock').open('a')
    try:
        fcntl.flock(_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        messagebox.showinfo(title, '计算器已在运行。')
        return False
    return True


def configure_panel(header, root):
    def authorize():
        import Quartz
        if not Quartz.CGRequestScreenCaptureAccess():
            messagebox.showinfo('允许读取窗口', '请在系统设置 → 隐私与安全性 → 屏幕与系统音频录制中允许当前程序，然后完全退出并重新打开。', parent=root)

    def refresh():
        menu.delete(0, 'end')
        if not picker.permission:
            menu.add_command(label='授权录屏…', command=authorize)
            return
        def choose(key):
            picker.selection = key

        def choice(key, label):
            menu.add_command(label=('✓ ' if picker.selection == key else '    ') + label,
                             command=lambda: choose(key))
        choice(None, '自动识别游戏标题')
        menu.add_separator()
        for key, label in picker.choices:
            choice(key, label)

    button = ttk.Menubutton(header, text='选窗口', style='Panel.TMenubutton', cursor='hand2')
    menu = tk.Menu(button, tearoff=False, postcommand=refresh)
    button.configure(menu=menu)
    button.pack(side='left', padx=3)


class CalculatorBackdrop:
    auto_dock = False

    def __init__(self, root, table, preferences=None):
        self.root = root
        self.path = preferences or user_folder() / '外观.json'
        try:
            data = json.loads(self.path.read_text('utf8'))
            self.saved = min(70, max(0, int(data.get('opacity', 0))))
            self.show_recommendations = bool(data.get('recommendations', True))
        except (OSError, ValueError, AttributeError, TypeError):
            self.saved = 0
            self.show_recommendations = True
        self.percent = self.saved

    def set(self, value):
        self.percent = min(70, max(0, round(float(value))))
        self.root.attributes('-alpha', 1 - self.percent / 100)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(dict(opacity=self.percent,
                                             recommendations=self.show_recommendations)), 'utf8')


class EdgeDock:
    """The regular topmost panel stays visible on macOS."""
    def __init__(self, root, backdrop, width):
        pass

    def expand(self):
        pass

    def tick(self, enabled, reviewing):
        pass

    def show(self, view, clues, mean):
        pass
