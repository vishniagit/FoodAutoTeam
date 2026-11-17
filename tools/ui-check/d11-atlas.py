"""Compose D11 native-width before/after captures into sixteen bounded PNGs."""
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

work = Path(os.environ['TMPDIR']).resolve()
assert work.parent == Path('/tmp') and work.name.startswith('codex-D11-')
destination = Path(__file__).resolve().parents[2] / 'docs/platform/reports/D11-shots'
destination.mkdir(exist_ok=True)
font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 18)
for screen in ('home', 'tasks', 'products', 'sales', 'finance', 'settings', 'dialog', 'menu'):
    for theme in ('light', 'dark'):
        atlas = Image.new('RGB', (1830, 1984), '#e4e6ea')
        draw = ImageDraw.Draw(atlas)
        for row, phase in enumerate(('before', 'after')):
            top = row * 992
            for left, width in ((0, 1440), (1440, 390)):
                draw.text((left + 12, top + 4), f'{phase} / {width} / {theme}', fill='#20242c', font=font)
                with Image.open(work / phase / f'{screen}-{width}-{theme}.png') as shot:
                    assert shot.size == (width, 960)
                    atlas.paste(shot.convert('RGB'), (left, top + 32))
        path = destination / f'{screen}-{theme}.png'
        for colors in (256, 192, 128, 96):
            atlas.quantize(colors=colors, method=Image.Quantize.MEDIANCUT).save(path, optimize=True)
            if path.stat().st_size <= 300_000:
                break
        assert path.stat().st_size <= 300_000, path
print('PASS: 16 PNGs; native 1440/390 px tiles, light/dark, before/after; each <= 300 KB')
