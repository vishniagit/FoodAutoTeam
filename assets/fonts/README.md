# PDF font

Noto Sans is bundled for portable Cyrillic PDF rendering. `OFL.txt` carries the
upstream SIL Open Font License 1.1 and copyright notice. `provenance.json` records
the official Google Fonts source URL, exact asset SHA-256 and size. The upstream
font is variable; ReportLab uses its default regular/normal-width outlines.

The application never downloads a font at runtime. `scripts/fetch_noto_font.py`
is a manual maintenance tool; review upstream updates before replacing this asset.
Validate physical PDF dimensions, Cyrillic extraction and rendered output after
any replacement. No local Windows font or proprietary font is required in Docker.

Upstream: https://github.com/google/fonts/tree/main/ofl/notosans
