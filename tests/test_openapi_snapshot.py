"""The committed OpenAPI snapshot and generated web types must follow the API code."""
import json
from pathlib import Path
from apps.api.main import app

ROOT = Path(__file__).resolve().parents[1]
FIX = ('Обновите: python scripts/export_openapi.py && '
       'pnpm --dir tools/api-types generate')


def test_openapi_snapshot_matches_the_application():
    saved = json.loads((ROOT/'packages'/'shared-types'/'openapi.json').read_text(encoding='utf-8'))
    current = json.loads(json.dumps(app.openapi(), ensure_ascii=False))
    missing = sorted(set(current['paths'])-set(saved['paths']))
    assert not missing, f'{len(missing)} путей нет в openapi.json, например {missing[:5]}. {FIX}'
    assert saved == current, 'openapi.json отличается от кода API. '+FIX


def test_generated_web_types_cover_every_path():
    types = (ROOT/'apps'/'web'/'lib'/'api.generated.d.ts').read_text(encoding='utf-8')
    paths = json.loads((ROOT/'packages'/'shared-types'/'openapi.json').read_text(encoding='utf-8'))['paths']
    missing = [path for path in paths if f'"{path}": {{' not in types]
    assert not missing, f'{len(missing)} путей нет в api.generated.d.ts, например {missing[:5]}. {FIX}'
