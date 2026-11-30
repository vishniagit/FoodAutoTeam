"""The API snapshot and the platform client follow the code."""
import json
from pathlib import Path
from apps.api.main import app

ROOT = Path(__file__).resolve().parents[1]
FIX = 'Обновите контракт командой pnpm --dir apps/platform generate:api.'


def test_openapi_snapshot_matches_the_application():
    saved = json.loads((ROOT/'packages'/'shared-types'/'openapi.json').read_text(encoding='utf-8'))
    current = json.loads(json.dumps(app.openapi(), ensure_ascii=False))
    missing = sorted(set(current['paths'])-set(saved['paths']))
    assert not missing, f'{len(missing)} путей нет в openapi.json, например {missing[:5]}. {FIX}'
    assert saved == current, 'openapi.json отличается от кода API. '+FIX


def test_generated_platform_types_cover_every_platform_path():
    from scripts.export_openapi import platform_schema
    types = (ROOT/'apps'/'platform'/'src'/'api'/'schema.d.ts').read_text(encoding='utf-8')
    paths = platform_schema(app.openapi())['paths']
    missing = [path for path in paths if f'"{path}": {{' not in types]
    assert not missing, f'{len(missing)} путей нет в schema.d.ts, например {missing[:5]}. {FIX}'


def test_compatibility_routes_cover_platform_and_assistant_callers():
    from apps.api.services.assistant import SOURCES

    paths = app.openapi()['paths']
    retained = {
        'get': ('/health', '/notifications/inbox', '/notifications/inbox/summary', '/assistant/status',
                '/assistant/conversations', '/assistant/conversations/{conversation_id}', '/assistant/answers/{call_id}',
                '/notification-settings/digest', '/samples', '/design/assets/{asset_id}/image',
                '/attachments/{attachment_id}/download', '/v2/chats/task-files/{task_id}/{file_id}',
                '/v2/chats/{chat_id}/files/{file_id}'),
        'post': ('/auth/local/login', '/auth/logout', '/assistant/ask', '/notifications/inbox/read',
                 '/integrations/onec/stock', '/catalog/{sku_id}/archive'),
        'put': ('/v2/products/{sku_id}/bundle', '/assistant/messages/{message_id}/rating'),
        'patch': ('/v2/products/{sku_id}/data', '/v2/chats/{chat_id}'),
        'delete': ('/assistant/conversations/{conversation_id}',),
    }
    for method, endpoints in retained.items():
        assert all(method in paths.get(path, {}) for path in endpoints)
    assert all('get' in paths.get(source[0], {}) for source in SOURCES.values())
    assert {'/auth/demo', '/crm/customers', '/v2/b2b/orders', '/catalog-page'}.isdisjoint(paths)
