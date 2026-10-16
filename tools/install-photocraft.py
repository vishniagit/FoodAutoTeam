"""Install the pinned upstream PhotoCraft web release and retain our local bridge."""
from pathlib import Path
import hashlib
import io
import urllib.request
import zipfile

VERSION = '0.9.0'
SHA256 = 'b3fa5ab6a9d32bc5ff7dfdde31939a2337471a196a2e70f1ff961a61b1bb02e6'
URL = f'https://github.com/storytold/photocraft/releases/download/v{VERSION}/photocraft-web-{VERSION}.zip'
TARGET = Path(__file__).resolve().parents[1] / 'apps/web/public/vendor/photocraft'
FILES = ('index.html', 'photocraft-web-4cc0a6fe355463b6.js', 'photocraft-web-4cc0a6fe355463b6_bg.wasm', 'LICENSE-APACHE', 'LICENSE-MIT')


def main():
    with urllib.request.urlopen(URL, timeout=90) as response:
        archive = response.read(32 * 1024 * 1024)
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise SystemExit('PhotoCraft archive checksum mismatch; nothing installed')
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        content = {name: bundle.read(f'photocraft-web-{VERSION}/{name}') for name in FILES}
    content['index.html'] = content['index.html'].replace(b'</head>', b'<script src="./foodautoteam-bridge.js" defer></script></head>')
    TARGET.mkdir(parents=True, exist_ok=True)
    for name, data in content.items():
        (TARGET / name).write_bytes(data)
    print(f'PhotoCraft {VERSION} installed; verified SHA-256 {SHA256}')


if __name__ == '__main__':
    main()
