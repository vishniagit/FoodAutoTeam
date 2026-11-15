"""Enumerate effective /v3 dependencies without starting an API or opening a DB."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def matrix(app):
    from fastapi.routing import iter_route_contexts
    from apps.api.security import actor
    for context in iter_route_contexts(app.routes):
        if not (context.path or '').startswith('/v3/'):
            continue
        calls = []
        def visit(dependency):
            if dependency.call:
                calls.append(dependency.call)
            for child in dependency.dependencies:
                visit(child)
        visit(context.dependant)
        guards = {}
        for call in calls:
            if getattr(call, '__module__', '') == 'apps.api.security' and getattr(call, '__name__', '') == 'dependency':
                for cell in call.__closure__ or ():
                    if isinstance(cell.cell_contents, str):
                        guards[cell.cell_contents] = call
        for method in sorted(context.methods):
            yield {'route': method+' '+context.path, 'actor': actor in calls,
                   'permissions': sorted(guards), 'guards': guards,
                   'handler': context.endpoint.__module__+'.'+context.endpoint.__name__}


if __name__ == '__main__':
    from apps.api.main import app
    for row in matrix(app):
        print(json.dumps({k: v for k, v in row.items() if k != 'guards'}, ensure_ascii=False))
