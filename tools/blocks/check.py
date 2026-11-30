"""Inventory the block map, check Python imports and select block tests."""
import argparse
import ast
from collections import Counter
from importlib.util import resolve_name
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
MAP = ROOT / 'tools/blocks/blocks.json'
BASELINE = MAP.with_name('baseline.json')
ROOTS = ('apps/api', 'apps/worker', 'apps/platform/src', 'tests')
AREAS = ('server', 'frontend', 'tests')


def matcher(pattern):
    expression = re.escape(pattern).replace(r'\*\*', '.*').replace(r'\*', '[^/]*')
    return re.compile(expression).fullmatch


def inventory():
    result = subprocess.check_output(
        ['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', *ROOTS],
        cwd=ROOT,
    )
    return sorted({p for p in result.decode().split('\0') if p and (ROOT / p).is_file()})


def ownership(blocks, paths):
    patterns = [(name, matcher(pattern)) for name, block in blocks.items()
                for area in AREAS for pattern in block[area]]
    result = {}
    duplicates = []
    for path in paths:
        found = [name for name, matches in patterns if matches(path)]
        if len(found) == 1:
            result[path] = found[0]
        else:
            duplicates.append(f'{path}: {", ".join(found) or "no block"}')
    if duplicates:
        raise ValueError('Each file must match exactly one ownership pattern:\n' + '\n'.join(duplicates))
    for name, block in blocks.items():
        for pattern in block['public']:
            targets = [path for path in paths if matcher(pattern)(path)]
            if not targets or any(result[path] != name for path in targets):
                raise ValueError(f'{name}: public entry must match files owned by this block: {pattern}')
        for dependency in block['depends_on']:
            if dependency not in blocks or dependency == name:
                raise ValueError(f'{name}: invalid dependency {dependency}')
    return result


def module_name(path):
    return path.removesuffix('.py').removesuffix('/__init__').replace('/', '.')


def python_edges(paths):
    py = [path for path in paths if path.endswith('.py')]
    modules = {module_name(path): path for path in py}
    test_names = {Path(path).stem: path for path in py if Path(path).parent == Path('tests')}
    modules.update(test_names)
    for path in py:
        module = module_name(path)
        package = module if path.endswith('/__init__.py') else module.rpartition('.')[0]
        tree = ast.parse((ROOT / path).read_bytes(), filename=path)
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                name = node.module or ''
                if node.level:
                    if not package or node.level > len(package.split('.')):
                        continue
                    name = resolve_name('.' * node.level + name, package)
                targets = [f'{name}.{alias.name}' if f'{name}.{alias.name}' in modules else name
                           for alias in node.names]
            elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
                name = node.args[0].value
                function = node.func
                if isinstance(name, str) and (
                    isinstance(function, ast.Name) and function.id in {'__import__', 'import_module'}
                    or isinstance(function, ast.Attribute) and function.attr == 'import_module'
                ):
                    if name.startswith('.') and package and len(name) - len(name.lstrip('.')) <= len(package.split('.')):
                        name = resolve_name(name, package)
                    targets = [name]
            for target in targets:
                if target in modules and modules[target] != path:
                    yield path, modules[target]


def violations(blocks, owners, edges):
    public = {path for path, name in owners.items()
              if any(matcher(pattern)(path) for pattern in blocks[name]['public'])}
    return sorted({(source, target) for source, target in edges
                   if owners[source] != owners[target] and target not in public})


def difference(current, baseline):
    return sorted(set(current) - set(baseline)), sorted(set(baseline) - set(current))


def affected(blocks, name):
    if name not in blocks:
        raise ValueError(f'Unknown block {name!r}. Available: {", ".join(blocks)}')
    return {name, *(block for block, config in blocks.items() if name in config['depends_on'])}


def test_selection(blocks, owners, name):
    selected = affected(blocks, name)
    pytest = [path for path, owner in owners.items() if path.startswith('tests/') and
              Path(path).name.startswith('test_') and path.endswith('.py') and owner in selected]
    vitest = [path.removeprefix('apps/platform/') for path, owner in owners.items()
              if path.startswith('apps/platform/src/') and re.search(r'\.test\.tsx?$', path) and owner == name]
    return {'blocks': sorted(selected), 'pytest': pytest, 'vitest': vitest}


def run_checks(selection):
    with tempfile.TemporaryDirectory(prefix='codex-BLK-check-') as temporary:
        env = dict(os.environ, TMPDIR=temporary, DATABASE_URL='sqlite://')
        commands = []
        if selection['pytest']:
            commands.append([
                sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
                '--basetemp', str(Path(temporary) / 'pytest'), *selection['pytest'],
            ])
        else:
            print('No pytest files selected.', flush=True)
        if selection['vitest']:
            commands.append(['pnpm', '--dir', 'apps/platform', 'exec', 'vitest', 'run', *selection['vitest']])
        else:
            print('No Vitest files selected.', flush=True)
        commands.append(['pnpm', '--dir', 'apps/platform', 'typecheck'])
        failures = [command[0:4] for command in commands if subprocess.call(command, cwd=ROOT, env=env)]
    if failures:
        raise SystemExit(f'Failed checks: {failures}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('python', 'run'))
    parser.add_argument('block', nargs='?')
    parser.add_argument('--emit', action='store_true', help='Print observed Python violations as JSON')
    parser.add_argument('--list', action='store_true', help='Print selected files without running tests')
    args = parser.parse_args()
    blocks = json.loads(MAP.read_text())['blocks']
    paths = inventory()
    owners = ownership(blocks, paths)
    if args.command == 'run':
        if not args.block:
            parser.error('Specify a block. Available: ' + ', '.join(blocks))
        if args.block not in blocks:
            parser.error('Unknown block. Available: ' + ', '.join(blocks))
        selection = test_selection(blocks, owners, args.block)
        if args.list:
            print(json.dumps(selection, ensure_ascii=False, indent=2))
        else:
            print('pytest blocks: ' + ', '.join(selection['blocks']), flush=True)
            run_checks(selection)
        return
    found = violations(blocks, owners, python_edges(paths))
    if args.emit:
        print(json.dumps(found))
        return
    expected = [tuple(row) for row in json.loads(BASELINE.read_text())['python']]
    added, stale = difference(found, expected)
    if added or stale or len(expected) != len(set(expected)):
        for label, edges in [('new', added), ('remove from baseline', stale)]:
            for source, target in edges:
                print(f'{label}: {source} -> {target}', file=sys.stderr)
        raise SystemExit('Python block boundaries differ from baseline')
    pairs = Counter((owners[source], owners[target]) for source, target in found)
    print(f'{len(paths)} files, {len(found)} Python violations. Top pairs: {pairs.most_common(5)}')


if __name__ == '__main__':
    main()
