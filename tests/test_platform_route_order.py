from fastapi.routing import APIRoute, iter_route_contexts
from starlette.routing import replace_params

from apps.api.main import app


def test_documented_platform_routes_are_not_shadowed():
    paths = app.openapi()['paths']
    examples = {
        'StringConvertor': 'route-probe',
        'PathConvertor': 'route-probe',
        'IntegerConvertor': 123,
        'FloatConvertor': 1.25,
        'UUIDConvertor': '00000000-0000-4000-8000-000000000001',
    }
    earlier = []
    shadowed = []
    checked = set()
    for route in iter_route_contexts(app.routes):
        if not isinstance(route.original_route, APIRoute) or not route.path.startswith('/v3/'):
            continue
        params = {name: examples[type(converter).__name__]
                  for name, converter in route.param_convertors.items()}
        url, _ = replace_params(route.path_format, route.param_convertors, params)
        for method in sorted(route.methods):
            if route.include_in_schema and method.lower() in paths.get(route.path_format, {}):
                checked.add((method.lower(), route.path_format))
                for preceding in earlier:
                    if method in preceding.methods and preceding.path_regex.fullmatch(url):
                        shadowed.append(f'{method} {route.path_format} is shadowed by {preceding.path_format}')
                        break
        earlier.append(route)

    assert checked == {(method, path) for path, operations in paths.items()
                       if path.startswith('/v3/') for method in operations if method != 'parameters'}
    assert not shadowed, '\n'.join(shadowed)
