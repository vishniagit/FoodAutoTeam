"""Export the full core contract or the independently generated platform subset."""
import argparse
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from apps.api.main import app

AUTH_PATHS = {'/auth/local/login', '/auth/local/setup', '/auth/logout', '/auth/login', '/auth/callback', '/me',
              '/notifications/inbox', '/notifications/inbox/summary', '/notifications/inbox/read',
              '/assistant/status', '/assistant/ask', '/assistant/answers/{call_id}',
              '/assistant/conversations', '/assistant/conversations/{conversation_id}',
              '/assistant/messages/{message_id}/rating', '/notification-settings/digest'}


def platform_schema(schema):
    paths = {key: value for key, value in schema['paths'].items() if key.startswith('/v3/') or key in AUTH_PATHS}
    # Keep only transitively referenced schemas, rather than shipping all
    # legacy API objects into the platform's TypeScript compilation.
    definitions = schema.get('components', {}).get('schemas', {})
    used = {}
    def visit(value):
        if isinstance(value, dict):
            ref = value.get('$ref', '')
            if ref.startswith('#/components/schemas/'):
                name = ref.rsplit('/', 1)[-1]
                if name not in used:
                    used[name] = definitions[name]
                    visit(definitions[name])
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(paths)
    return {**schema, 'paths': paths, 'components': {**schema.get('components', {}), 'schemas': used}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', action='store_true')
    parser.add_argument('--output', type=Path, default=root / 'packages/shared-types/openapi.json')
    args = parser.parse_args()
    schema = app.openapi()
    if args.platform:
        schema = platform_schema(schema)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(schema, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(args.output)


if __name__ == '__main__':
    main()
