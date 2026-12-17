"""Launch the desktop calculator or check an installation without recording."""
import os
import sys


def self_test():
    import tkinter as tk
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from auction.app import Calculator, CalculatorVision, Panel, bank

    if sys.platform == 'darwin':
        from auction.platforms.macos.capture import check_sdk
        check_sdk()
    vision = CalculatorVision()
    if 'CPUExecutionProvider' not in vision.reader.session.get_providers():
        raise RuntimeError('Missing ONNX CPU provider')
    for entry in (0, 50000, 100000):
        bank(entry)
    with TemporaryDirectory() as tmp:
        root = tk.Tk()
        root.withdraw()
        reader = Calculator()
        try:
            Panel(root, reader, Path(tmp) / 'settings.json')
            root.update_idletasks()
        finally:
            reader.stop.set()
            reader.ranking.close()
            root.destroy()


if __name__ == '__main__':
    os.environ['OPENBLAS_NUM_THREADS'] = '1'
    if '--self-test' in sys.argv:
        self_test()
        print('OK')
    else:
        from auction.app import main
        main()
