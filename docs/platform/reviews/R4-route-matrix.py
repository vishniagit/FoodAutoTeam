import sys, os
sys.path.insert(0, os.path.expanduser('~/Foodautoteam-wt/INT'))
from fastapi.routing import APIRoute
from apps.api.main import app
def names(dep_list_calls, out):
    for c in dep_list_calls:
        if getattr(c, '__name__', '') == 'dependency' and c.__closure__:
            for cell in c.__closure__:
                v = cell.cell_contents
                if isinstance(v, str): out.add('req:' + v)
        else:
            out.add(getattr(c, '__name__', str(c)))
def deps(d, out):
    for sub in d.dependencies:
        names([sub.call], out); deps(sub, out)
    return out
def walk(routes, prefix, extra):
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r, extra
        elif type(r).__name__ == '_IncludedRouter':
            ctx = r.include_context
            yield from walk(r.original_router.routes, prefix + ctx.prefix, extra + list(ctx.dependencies) + list(r.original_router.dependencies))
for path, r, extra in walk(app.routes, '', []):
    if '/v3/' not in path and not path.endswith('/v3'): continue
    s = deps(r.dependant, set())
    from fastapi.dependencies.utils import get_parameterless_sub_dependant
    for e in extra:
        names([e.dependency], s)
        try: deps(get_parameterless_sub_dependant(depends=e, path=path), s)
        except Exception: pass
    reqs = sorted(x for x in s if x.startswith('req:'))
    flag = '' if reqs else ('ACTOR-ONLY' if 'actor' in s else 'NO-AUTH')
    for m in sorted(r.methods):
        print(m, path, r.endpoint.__module__.rsplit('.',1)[-1]+'.'+r.endpoint.__name__, ','.join(reqs), flag, sep='\t')
