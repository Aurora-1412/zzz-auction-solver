"""Keep the platform SDKs out of the shared solver and vision layers."""
import sys

MACOS = sys.platform == 'darwin'

if MACOS:
    from .macos.capture import GameSource
    from .macos.desktop import CalculatorBackdrop, EdgeDock, prepare_desktop, configure_panel
elif sys.platform == 'win32':
    from .windows.capture import GameSource
    from .windows.backdrop import CalculatorBackdrop
    from .windows.dock import EdgeDock
    from .windows import prepare_desktop

    def configure_panel(header, root):
        pass
else:
    raise RuntimeError('Auction Ladder requires Windows or macOS')
