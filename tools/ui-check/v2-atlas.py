"""Build V2 before/after atlases from live-stand captures (V2_WORK=/tmp/codex-V2-*)."""
import os
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

work=Path(os.environ['V2_WORK']).resolve()
if not str(work).startswith('/tmp/codex-V2-'): raise ValueError('Use a private V2 directory')
destination=Path(__file__).resolve().parents[2]/'docs/platform/reports/V2-evidence'
destination.mkdir(parents=True,exist_ok=True)
font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',17)
heading=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',22)
groups=['home','sales-trends','sales-geography','sales-operations','finance','supply','products','insights','feedback','reports','tables','research']
def group(row):
 key=row['id']
 if key.startswith('home.') or key in ('kpi','movers','tasks'):return 'home'
 if key=='sales.daily' or key.startswith('sales.trends.'):return 'sales-trends'
 if key=='sales.abc' or key.startswith('sales.geo.'):return 'sales-geography'
 if key.startswith('sales.'):return 'sales-operations'
 for prefix,name in [('finance.','finance'),('supply.','supply'),('product.','products'),('insights-','insights'),('feedback.','feedback'),('report.','reports'),('report-transfer','reports'),('table.','tables'),('research.','research')]:
  if key.startswith(prefix):return name
 if key.startswith('screen:'):
  route=row['route'].split('?')[0].lstrip('/')
  return {'new-products':'research','sales':'sales-operations'}.get(route,route)
 return 'reports'

def records(folder):
 raw=json.loads((work/folder/'inventory.json').read_text())
 rows=raw['inventory']
 for row in rows:
  row['source_id']=row['id']
  if row['id'] in ['report.preview.line','report.preview.auto']:row['id']='report.preview'
  row['raw_folder']=folder;row['group']=group(row)
 return rows
before=records('before-final')
after=records('after-final') + [r for r in records('wide-final') if r['theme']=='light']
dark=records('dark-final') + [r for r in records('wide-final') if r['theme']=='dark']
all_rows=[]
for state,rows in [('before',before),('after',after),('dark',dark)]:
 for row in rows:all_rows.append({**row,'state':state})
metadata=[]
for theme in ['light','dark']:
 for width in [1440,390,1920]:
  for category in groups:
   if (theme=='dark' or width==1920) and category not in ['home','sales-trends','finance']:continue
   left={r['id']:r for r in before if r['width']==width and r['group']==category and theme=='light'}
   right={r['id']:r for r in (after if theme=='light' else dark) if r['width']==width and r['group']==category and r['theme']==theme}
   ids=list(dict.fromkeys([*left,*right]))
   if theme=='light' and width!=1920:
    ids=[key for key in ids if not key.startswith('screen:') or (key in left and key in right)]
   if not ids:continue
   columns=2 if theme=='light' and width!=1920 else 1
   images={}
   column_width=356 if width==390 else 1150
   heights={}
   for key in ids:
    row_height=100
    for side,records_map in [('before',left),('after',right)]:
     record=records_map.get(key)
     if not record:continue
     picture=Image.open(work/record['raw_folder']/record['file']).convert('RGB')
     if picture.width>2000:
      picture=picture.resize((2000,round(picture.height*2000/picture.width)))
     images[(side,key)]=picture
     column_width=max(column_width,picture.width)
     row_height=max(row_height,picture.height)
    heights[key]=row_height+48
   canvas=Image.new('RGB',(columns*(column_width+24)+24,sum(heights.values())+104),'#f6f7f4' if theme=='light' else '#15231b')
   draw=ImageDraw.Draw(canvas)
   ink='#172d24' if theme=='light' else '#e5eee7'
   draw.text((20,14),f'{category} · {width}px · {theme} · head',font=heading,fill=ink)
   for index,side in enumerate(['before','after'] if columns==2 else ['after']):
    draw.text((24+index*(column_width+24),55),'До · исходный HEAD' if side=='before' else 'После · V2',font=font,fill=ink)
   y=94
   for key in ids:
    draw.text((24,y),key,font=font,fill=ink)
    for index,side in enumerate(['before','after'] if columns==2 else ['after']):
     x=24+index*(column_width+24)
     picture=images.get((side,key))
     if picture:canvas.paste(picture,(x,y+28))
     else:draw.text((x,y+32),'См. состояние источника в inventory.json',font=font,fill=ink)
    y+=heights[key]
   filename=f'{category}-{theme}-{width}.png'
   canvas.save(destination/filename,optimize=True)
   for key in ids:metadata.append({'id':key,'width':width,'theme':theme,'atlas':filename,'before':key in left,'after':key in right})

for capture in all_rows:
 match=next((r for r in metadata if r['id']==capture['id'] and r['width']==capture['width'] and r['theme']==capture['theme']),None)
 if match:capture['atlas']=match['atlas']
 capture.pop('raw_folder',None)
 capture.pop('file',None)
(destination/'inventory.json').write_text(json.dumps({'screenshots':metadata,'captures':all_rows},ensure_ascii=False,indent=2))
print(f'{len(list(destination.glob("*.png")))} PNG atlases; {len(metadata)} chart/width/theme records')
