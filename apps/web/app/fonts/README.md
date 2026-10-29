# Web font

`NotoSans-Web.woff2` (107 KB) is the interface font, cut from `assets/fonts/NotoSans-Regular.ttf`
(upstream variable Noto Sans, 2 MB, kept for PDF rendering). SIL Open Font License 1.1, see `OFL.txt`.

- width axis pinned to normal, weight axis kept at 300–800;
- Latin, Cyrillic, general punctuation, ₽, №, letterlike symbols, arrows, math and geometric
  shapes (glyphs the upstream font lacks still fall back to the system font);
- every OpenType feature kept, including `tnum` for tabular figures; hinting dropped.

Rebuild after replacing the upstream TTF (fonttools + brotli):

```
python -m fontTools.varLib.instancer assets/fonts/NotoSans-Regular.ttf wdth=100 wght=300:800 -o /tmp/inst.ttf
python -m fontTools.subset /tmp/inst.ttf --output-file=apps/web/app/fonts/NotoSans-Web.woff2 --flavor=woff2 \
  --layout-features='*' --no-hinting --desubroutinize \
  --unicodes="U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0300-0301,U+0400-04FF,U+2000-206F,U+20AC,U+20BD,U+2100-214F,U+2190-21FF,U+2200-22FF,U+25A0-25FF,U+2713,U+FEFF,U+FFFD"
```
