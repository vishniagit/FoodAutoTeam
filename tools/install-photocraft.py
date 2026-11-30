"""Install a verified PhotoCraft bundle from a local directory."""
import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'apps/platform/photocraft.manifest.json'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='PhotoCraft bundle from an existing platform build')
    parser.add_argument('--destination', type=Path, default=ROOT / '.tools/photocraft')
    args = parser.parse_args()
    source = args.source.resolve()
    target = args.destination.resolve()
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        path = source / name
        try:
            with path.open('rb') as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        except OSError:
            parser.error(f'PhotoCraft: не удалось прочитать {name}')
        if actual != expected:
            parser.error(f'PhotoCraft: не совпадает SHA-256 ({name})')
    if source != target:
        for name in manifest['files']:
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            copyfile(source / name, path)
    print(f"PhotoCraft {manifest['version']}: {target}")


if __name__ == '__main__':
    main()
