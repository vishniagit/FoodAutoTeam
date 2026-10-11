"""Run: .venv/Scripts/python.exe scripts/export_openapi.py"""
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from apps.api.main import app

destination = root / 'packages' / 'shared-types' / 'openapi.json'
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(destination)
