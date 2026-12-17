from tkinter import ttk
import sys

BG='#171a1c'
PANEL='#22272a'
ROW_ALT='#282d30'
EDGE='#3b4244'
TEXT='#f1f3ed'
MUTED='#b8c0be'
LIME='#e0f778'
INK='#1c2316'
AMBER='#ffd993'
MINT='#9ce0ca'
UI='PingFang SC' if sys.platform=='darwin' else 'Microsoft YaHei UI'
NUM='Menlo' if sys.platform=='darwin' else 'Consolas'
RARITY={'Z':'#ff8b79','S':'#ffd169','A':'#cd9bf5','B':'#80baff','C':'#88d5a2'}
CLUE_COLORS={'首选':LIME,'次选':MINT,'第三':RARITY['B']}


def clue_priority(label):
    return next((rank for rank in CLUE_COLORS if label.endswith(rank)), '')


def dark_caption(window):
    if sys.platform!='win32':return
    import ctypes
    hwnd=ctypes.windll.user32.GetParent(window.winfo_id())
    enabled=ctypes.c_int(1)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(enabled),ctypes.sizeof(enabled))


def table_style(parent):
    style=ttk.Style(parent)
    # The native Windows heading ignores background colours. Clam honours the palette.
    if style.theme_use()!='clam':style.theme_use('clam')
    style.configure('HUD.Treeview',background=PANEL,fieldbackground=PANEL,foreground=TEXT,
                    lightcolor=PANEL,darkcolor=PANEL,bordercolor=EDGE,
                    borderwidth=0,relief='flat',font=(NUM,10))
    style.configure('HUD.Treeview.Heading',background=BG,foreground=MUTED,relief='flat',
                    font=(UI,9),padding=(6,3),borderwidth=0)
    style.map('HUD.Treeview.Heading',background=[('active',BG)])
    style.map('HUD.Treeview',background=[('selected','#3d4a39')],foreground=[('selected',TEXT)])
    return style


def mac_controls(parent):
    # Aqua draws native button faces even when Tk specifies a dark background.
    style = ttk.Style(parent)
    if style.theme_use() != 'clam':
        style.theme_use('clam')
    for name, bg, fg in (
        ('Panel.TButton', PANEL, TEXT), ('Tool.TButton', EDGE, TEXT),
        ('Accent.TButton', EDGE, LIME), ('Selected.TButton', LIME, INK),
        ('Review.TButton', EDGE, TEXT), ('Tab.TButton', PANEL, MUTED),
        ('Switch.TButton', PANEL, MINT), ('Panel.TMenubutton', PANEL, TEXT),
        ('Panel.TCheckbutton', PANEL, TEXT),
    ):
        review = name == 'Review.TButton'
        style.configure(name, background=bg, foreground=fg, arrowcolor=LIME,
                        font=(UI, 12 if review else 11, 'bold' if review else 'normal'),
                        padding=(7, 6 if review else 3), width=0, relief='flat',
                        borderwidth=0, focuscolor=MINT, indicatorsize=12,
                        indicatorbackground=EDGE, indicatormargin=(0, 0, 5, 0))
        style.map(name, background=[('disabled', PANEL), ('pressed', MINT),
                                    ('active', '#495457')],
                  foreground=[('disabled', '#929d9e'), ('pressed', INK), ('active', TEXT)],
                  arrowcolor=[('disabled', MUTED), ('!disabled', LIME)],
                  indicatorbackground=[('selected', LIME), ('!selected', EDGE)])
    for axis in ('Horizontal', 'Vertical'):
        name = 'Panel.' + axis + '.TScrollbar'
        style.configure(name, background=EDGE, troughcolor=PANEL, arrowcolor=MUTED,
                        bordercolor=PANEL, lightcolor=EDGE, darkcolor=EDGE)
        style.map(name, background=[('active', '#495457')])
    style.configure('Panel.Horizontal.TScale', background=LIME, troughcolor=EDGE,
                    bordercolor=PANEL, lightcolor=LIME, darkcolor=LIME,
                    sliderlength=14, gripcount=0)
    style.map('Panel.Horizontal.TScale', background=[('active', MINT)])


def button(parent, *, variant='Panel', **options):
    import tkinter as tk
    if sys.platform != 'darwin':
        return tk.Button(parent, **options)
    shared = {key: options[key] for key in ('text', 'command', 'takefocus', 'width') if key in options}
    return ttk.Button(parent, style=variant+'.TButton', cursor='hand2', **shared)


def select_button(widget, selected, *, tab=False):
    if sys.platform == 'darwin':
        variant = 'Selected' if selected else ('Tab' if tab else 'Panel')
        widget.configure(style=variant+'.TButton')
    else:
        widget.configure(bg=LIME if selected else PANEL, fg=INK if selected else (MUTED if tab else TEXT))


def entry(parent, **options):
    import tkinter as tk
    if sys.platform == 'darwin':
        options.update(bg=EDGE, fg=TEXT, insertbackground=LIME, relief='flat',
                       highlightbackground=EDGE, highlightcolor=LIME, font=(NUM, 12))
    return tk.Entry(parent, **options)
