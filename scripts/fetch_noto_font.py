"""Fetch only the public Noto Sans font and license from its official repository."""
import hashlib,json,urllib.request
from pathlib import Path
from reportlab.pdfbase.ttfonts import TTFont
ROOT=Path(__file__).resolve().parents[1]
URL='https://raw.githubusercontent.com/google/fonts/main/ofl/notosans/NotoSans%5Bwdth,wght%5D.ttf'
LICENSE_URL='https://raw.githubusercontent.com/google/fonts/main/ofl/notosans/OFL.txt'
def read(url,limit):
    with urllib.request.urlopen(url,timeout=60) as response:data=response.read(limit+1)
    if len(data)>limit:raise RuntimeError('Public font asset exceeds safety limit')
    return data
font=read(URL,5*1024*1024);license_data=read(LICENSE_URL,20000)
if b'OPEN FONT LICENSE' not in license_data:raise RuntimeError('Expected OFL license missing')
destination=ROOT/'assets'/'fonts';destination.mkdir(parents=True,exist_ok=True)
font_path=destination/'NotoSans-Regular.ttf';font_path.write_bytes(font)
parsed=TTFont('NotoSansProbe',str(font_path))
if any(ord(char) not in parsed.face.charToGlyph for char in 'Черновик упаковки'):raise RuntimeError('Cyrillic coverage missing')
(destination/'OFL.txt').write_bytes(license_data)
metadata={'source_url':URL,'license_url':LICENSE_URL,'font_sha256':hashlib.sha256(font).hexdigest(),'bytes':len(font),'license':'SIL OFL 1.1','font_axes':'upstream variable font; ReportLab default outlines, normal width/regular weight'}
(destination/'provenance.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8')
print(json.dumps(metadata))
