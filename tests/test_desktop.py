import unittest
import sys
from unittest.mock import patch
from pathlib import Path
from auction.paths import CATALOG, MODELS, ASSETS, user_folder
from auction.platforms.macos.capture import WindowPicker, wait_for, GameSource, picker


class DesktopTests(unittest.TestCase):
    def test_resources(self):
        for path in [CATALOG, MODELS / 'reader.onnx', ASSETS / 'vision' / 'role-picker.png']:
            self.assertTrue(path.is_absolute() and path.is_file(), path)

    def test_application_support(self):
        with patch.object(sys, 'platform', 'darwin'):
            self.assertEqual(user_folder(), Path.home() / 'Library/Application Support/AuctionLadder')

    def test_manual_never_falls_back(self):
        menu = WindowPicker()
        entries = [((5, 1), '网页', '绝区零攻略'), ((2, 2), '游戏', 'Zenless Zone Zero')]
        self.assertEqual(menu.choose(entries), (2, 2))
        menu.selection = (5, 1)
        self.assertEqual(menu.choose(entries), (5, 1))
        self.assertIsNone(menu.choose([((3, 1), '另一进程', '绝区零'), entries[1]]))
        self.assertIsNone(menu.choose([]))

    def test_changed_selection_invalidates_previous_frame(self):
        source = GameSource()
        source.windows[(2, 3)] = object()
        source.attach((2, 3))
        with patch.object(picker, 'selection', (2, 4)), patch.dict(sys.modules, objc=object()):
            self.assertEqual(source.read(), (None, 0))
            self.assertTrue(source.error)
        source.close()
        self.assertFalse(source.control)

    def test_apple_completion(self):
        self.assertEqual(wait_for(lambda cb: cb(17, None)), 17)
        with self.assertRaises(RuntimeError):
            wait_for(lambda cb: cb(None, 'denied'))
        with self.assertRaises(TimeoutError):
            wait_for(lambda cb: None, timeout=.001)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS panel')
    def test_dark_review_controls(self):
        import tkinter as tk
        from tkinter import ttk
        from tempfile import TemporaryDirectory
        from auction.app import Calculator, Panel
        from auction.ui import theme as hud

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        reader = Calculator()
        self.addCleanup(reader.ranking.close)
        self.addCleanup(reader.stop.set)
        with TemporaryDirectory() as tmp:
            panel = Panel(root, reader, Path(tmp) / 'settings.json')
            panel.review_button.invoke()
            root.update_idletasks()
            style = ttk.Style(root)
            self.assertEqual(panel.review_button['text'], '返回本局')
            self.assertTrue(panel.picker.instate(['disabled']))
            for widget in (panel.review_button, panel.pause, panel.earlier, panel.picker):
                self.assertIsInstance(widget, ttk.Widget)
                self.assertIn(style.lookup(widget['style'], 'background', widget.state()),
                              (hud.EDGE, hud.PANEL))
            panel.transparency.set(7)
            self.assertEqual(panel.backdrop.percent, 7)
            panel.review_button.invoke()
            self.assertTrue(panel.picker.instate(['!disabled']))
            panel.tables.select('品质')
            self.assertEqual(str(panel.tables.buttons['品质']['style']), 'Selected.TButton')
