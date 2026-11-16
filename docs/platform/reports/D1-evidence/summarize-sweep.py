import json
from pathlib import Path
from collections import Counter
root=Path('/tmp/codex-D1-work')
runs=[root/'sweep-final', *sorted(root.glob('recheck-*'))]
coverage, defects, inputs={}, {}, []
def key(row):return tuple(row.get(name,'') for name in ('role','theme','width','route','tab'))
for run in runs:
 if not (run/'coverage.json').is_file():continue
 rows=json.loads((run/'coverage.json').read_text()); errors=json.loads((run/'defects.json').read_text())
 keys={key(row) for row in rows}
 for identity in keys:defects[identity]=[]
 for row in rows:coverage[key(row)]=row
 for row in errors:defects.setdefault(key(row),[]).append({k:v for k,v in row.items() if k not in ('crop','page')})
 inputs.append({'run':run.name,'states':len(rows),'defects':len(errors)})
errors=[error for group in defects.values() for error in group]
summary={'inputs':inputs,'unique_states':len(coverage),'matrix':dict(Counter(f"{r['role']}/{r['width']}/{r['theme']}" for r in coverage.values())),
 'remaining_defects':len(errors),'types':dict(Counter(row['type'] for row in errors)),
 'axe_violations':sum(row['type'].startswith('axe') for row in errors),
 'hover_limit':12,'checks':['legacy','content','hover','focus','axe'],
 'method':'Original sweep detectors and enumeration; six browser pages share one Chromium. Rechecks use unmodified bash tools/ui-check/sweep.sh. A rechecked state replaces that same state from the first pass.'}
(root/'sweep-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
(root/'sweep-effective-defects.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2))
(root/'sweep-effective-coverage.json').write_text(json.dumps(list(coverage.values()),ensure_ascii=False,indent=2))
print(json.dumps(summary,ensure_ascii=False,indent=2))
