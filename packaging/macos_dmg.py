"""Create a drag-to-Applications image, then test the mounted copy."""
import platform
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path('AuctionLadder.app/Contents/MacOS/AuctionLadder')


def run(*args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)


def main():
    arch = platform.machine()
    if platform.system() != 'Darwin' or arch not in ('arm64', 'x86_64'):
        raise SystemExit('Run on an Apple silicon or Intel Mac.')
    dist = ROOT / 'dist'
    run('lipo', dist / BINARY, '-verify_arch', arch)
    image = dist / f'AuctionLadder-macOS-{arch}.dmg'
    with TemporaryDirectory(prefix='auction-dmg-') as tmp:
        stage = Path(tmp) / 'stage'
        mount = Path(tmp) / 'mount'
        stage.mkdir()
        mount.mkdir()
        run('ditto', dist / 'AuctionLadder.app', stage / 'AuctionLadder.app')
        (stage / 'Applications').symlink_to('/Applications', target_is_directory=True)
        run('ditto', ROOT / 'notices', stage / 'notices')
        run('hdiutil', 'create', '-ov', '-format', 'UDZO', '-fs', 'HFS+',
            '-volname', 'AuctionLadder', '-srcfolder', stage, image)
        run('hdiutil', 'verify', image)
        run('hdiutil', 'attach', image, '-readonly', '-nobrowse', '-mountpoint', mount)
        try:
            if (mount / 'Applications').readlink() != Path('/Applications'):
                raise RuntimeError('Missing Applications shortcut')
            run(mount / BINARY, '--self-test', cwd=tmp)
        finally:
            run('hdiutil', 'detach', mount)
    print(image)


if __name__ == '__main__':
    main()
