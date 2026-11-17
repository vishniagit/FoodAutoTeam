import json, collections, re, hashlib
from pathlib import Path
base=Path('/tmp/codex-M6-work'); out=Path('docs/platform/reports/M6-evidence');out.mkdir(exist_ok=True)
fields=('role','theme','width','route','tab')
def key(row):return tuple(row.get(f,'') for f in fields)
def read(name,file):return json.loads((base/name/file).read_text())
def merge(names):
    coverage={}; defects={}
    for name in names:
        rows=read(name,'coverage.json'); issues=read(name,'defects.json')
        states={key(r) for r in rows}
        for k in states:defects[k]=[]
        for r in rows:coverage[key(r)]=r
        for d in issues:defects.setdefault(key(d),[]).append(d)
    return list(coverage.values()),[d for values in defects.values() for d in values]
def save(name,value): (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
def summarize(rows,defects):
    sections={}
    for row in rows:
        section=row['route'].split('?')[0].split('/')[1] or 'home'
        item=sections.setdefault(section,{'states':0,'text_geometry':0,'console':0,'other':0});item['states']+=1
    for d in defects:
        section=d['route'].split('?')[0].split('/')[1] or 'home'
        item=sections.setdefault(section,{'states':0,'text_geometry':0,'console':0,'other':0})
        field='console' if d['type']=='console-error' else 'other' if d['type'] in ['render-error','navigation-error','sweep-error','detector-error','theme-mismatch'] else 'text_geometry'
        item[field]+=1
    return {'states':len(rows),'defects':len(defects),'by_type':dict(collections.Counter(d['type']for d in defects)), 'sections':dict(sorted(sections.items())),
            'combinations':{' | '.join(map(str,k)):v for k,v in collections.Counter((r['role'],r['theme'],r['width'])for r in rows).items()},
            'api_errors':dict(collections.Counter(m for d in defects if d['type']=='console-error' for m in re.findall(r'(?:GET|POST) /api/[^|]+?: \d{3}',d['text'])))}
checks={}
for name,runs in [('before',['before-final','before-recheck']),('after',['after-complete','after-chats','after-rate-recheck','after-mobile-objects']),('desktop',['after-desktop','after-desktop-objects','after-desktop-chats']),('desktop_before',['before-desktop'])]:
    rows,defects=merge(runs);save(name+'-coverage.json',rows);save(name+'-defects.json',[{k:v for k,v in d.items() if k not in ('crop','page')} for d in defects]);checks[name]=summarize(rows,defects)
before=read('before-desktop','defects.json')
_,after=merge(['after-desktop','after-desktop-objects','after-desktop-chats'])
def sig(d):return tuple(d.get(f,'') for f in ('role','theme','width','route','tab','type','path','text'))
b=collections.Counter(sig(d) for d in before if d['type']!='console-error')
a=collections.Counter(sig(d) for d in after if d['type']!='console-error')
checks['desktop_new_geometry']=sum((a-b).values())
checks['desktop_removed_geometry']=sum((b-a).values())
checks['method']='Original sweep.cjs canonical routes and legacy/content detectors; repository buttonTextOverflow added to every state. Final pass also enumerates nested tab lists outside Tab.Content. A recheck replaces only the same role/theme/width/route/tab. Interrupted/offline states are excluded and rerun. Sources before changes served from a separate copy.'
save('summary.json',checks)
print(json.dumps(checks,ensure_ascii=False,indent=2))
