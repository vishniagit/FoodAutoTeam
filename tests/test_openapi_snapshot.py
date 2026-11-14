"""The API snapshot and each application's independent client follow the code."""
import json
from pathlib import Path
from apps.api.main import app

ROOT = Path(__file__).resolve().parents[1]
FIX = ('Обновите python scripts/export_openapi.py и соответствующий клиент '
       'tools/api-types: generate для legacy, generate:platform для /v3')


def test_openapi_snapshot_matches_the_application():
    saved = json.loads((ROOT/'packages'/'shared-types'/'openapi.json').read_text(encoding='utf-8'))
    current = json.loads(json.dumps(app.openapi(), ensure_ascii=False))
    missing = sorted(set(current['paths'])-set(saved['paths']))
    assert not missing, f'{len(missing)} путей нет в openapi.json, например {missing[:5]}. {FIX}'
    assert saved == current, 'openapi.json отличается от кода API. '+FIX


def test_generated_web_types_cover_every_path():
    types = (ROOT/'apps'/'web'/'lib'/'api.generated.d.ts').read_text(encoding='utf-8')
    paths = json.loads((ROOT/'packages'/'shared-types'/'openapi.json').read_text(encoding='utf-8'))['paths']
    missing = [path for path in paths if not path.startswith('/v3/') and f'"{path}": {{' not in types]
    assert not missing, f'{len(missing)} путей нет в api.generated.d.ts, например {missing[:5]}. {FIX}'


def test_generated_platform_types_cover_every_platform_path():
    from scripts.export_openapi import platform_schema
    types = (ROOT/'apps'/'platform'/'src'/'api'/'schema.d.ts').read_text(encoding='utf-8')
    paths = platform_schema(app.openapi())['paths']
    missing = [path for path in paths if f'"{path}": {{' not in types]
    assert not missing, f'{len(missing)} путей нет в schema.d.ts, например {missing[:5]}. {FIX}'
