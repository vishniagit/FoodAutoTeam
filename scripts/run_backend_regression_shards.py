"""Run all collected modules; keep PostgreSQL modules in one isolated process."""
import json
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
run = ROOT / 'artifacts' / 'tests' / ('backend-' + uuid4().hex)
run.mkdir(parents=True)
collection = subprocess.run([sys.executable, '-m', 'pytest', '--collect-only', '-q', '-p', 'no:cacheprovider'], cwd=ROOT, capture_output=True, text=True, encoding='utf-8')
if collection.returncode:
    raise SystemExit(collection.stdout + collection.stderr)
nodes = [line.strip() for line in collection.stdout.splitlines() if '::' in line and line.split('::', 1)[0].endswith('.py')]
if not nodes or len(set(nodes)) != len(nodes):
    raise SystemExit('Invalid collection: empty or duplicate node IDs')
counts = {}
for node in nodes:
    module = node.split('::', 1)[0]
    counts[module] = counts.get(module, 0) + 1
groups = [[], [], []]
weights = [0, 0, 0]
for module in sorted(counts, key=lambda name: (-counts[name], name)):
    source = (ROOT / module).read_text(encoding='utf-8').lower()
    index = 0 if any(marker in source for marker in ('postgres', 'psycopg', 'test_database_url')) else min((1, 2), key=lambda item: weights[item])
    groups[index].append(module)
    weights[index] += counts[module]
assert set(sum(groups, [])) == set(counts)
assert len(sum(groups, [])) == len(counts)
manifest = {'nodes': nodes, 'groups': groups, 'collected': len(nodes), 'weights': weights, 'postgres_group': 0}
(run / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({'run': str(run), 'collected': len(nodes), 'groups': weights}), flush=True)
children = []
try:
    for index, modules in enumerate(groups):
        log = (run / f'shard-{index}.log').open('w', encoding='utf-8')
        command = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '--basetemp', str(run / f'tmp-{index}'), '--junitxml', str(run / f'shard-{index}.xml'), *modules]
        child = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        children.append((child, log))
    while any(child.poll() is None for child, _ in children):
        print(json.dumps({'status': [child.poll() for child, _ in children]}), flush=True)
        time.sleep(20)
finally:
    for child, log in children:
        if child.poll() is None:
            child.terminate()
            child.wait()
        log.close()
totals = {'tests': 0, 'failures': 0, 'errors': 0, 'skipped': 0}
for index in range(len(groups)):
    suites = ET.parse(run / f'shard-{index}.xml').getroot().iter('testsuite')
    for suite in suites:
        for key in totals:
            totals[key] += int(suite.attrib.get(key, '0'))
result = {**totals, 'passed': totals['tests'] - totals['failures'] - totals['errors'] - totals['skipped'], 'exit_codes': [child.returncode for child, _ in children], 'collected': len(nodes)}
(run / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result), flush=True)
if totals['tests'] != len(nodes) or any(result['exit_codes']) or totals['failures'] or totals['errors']:
    raise SystemExit(1)
