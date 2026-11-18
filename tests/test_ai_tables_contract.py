"""P8 has an independently generated platform contract; legacy web is untouched."""
import json
import re
from pathlib import Path
from apps.api.main import app
from scripts.export_openapi import platform_schema


def test_platform_types_cover_all_p8_paths_and_transitive_schemas():
    schema = platform_schema(app.openapi())
    types = (Path(__file__).resolve().parents[1] / 'apps/platform/src/api/schema.d.ts').read_text()
    paths = {p:v for p,v in schema['paths'].items() if p.startswith('/v3/tables')}
    assert len(paths) == 27  # T24: templates, from-template, sync, source settings
    assert {'/v3/tables/templates', '/v3/tables/from-template', '/v3/tables/{identity}/sync', '/v3/tables/{identity}/source'} <= set(paths)
    assert '/v3/tables/{identity}/undo' in paths
    assert '/v3/tables/{identity}/ai-estimate' in paths
    for path in paths: assert '"' + path + '": {' in types
    definitions = schema['components']['schemas']
    def check(value):
        if isinstance(value,dict):
            if '$ref' in value:
                key = value['$ref'].rsplit('/',1)[-1]
                # Generated aliases may be unions or unknown (e.g. JsonValue),
                # not only object declarations.
                assert key in definitions and re.search(r'(?m)^\s*(?:' + re.escape(key) + '|' + re.escape(json.dumps(key)) + r'):\s', types)
            for child in value.values(): check(child)
        elif isinstance(value,list):
            for child in value: check(child)
    check(schema)
    for route in paths.values():
        for method,operation in route.items():
            if method not in ('get','post','patch','put','delete'): continue
            code = '201' if '201' in operation['responses'] else '202' if '202' in operation['responses'] else '200'
            content = operation['responses'][code]['content']
            if 'application/json' in content: assert '$ref' in content['application/json']['schema']
