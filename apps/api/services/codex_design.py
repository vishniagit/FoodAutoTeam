"""Local demo bridge: immutable requests for this workspace's Codex session."""
import hashlib
import json
import os
import heapq
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException


def directory(tenant):
    root = Path(os.getenv('PACKAGING_CODEX_DIR', str(Path(__file__).resolve().parents[3] / 'output/codex-design')))
    return root / hashlib.sha256(tenant.encode()).hexdigest()


def read(tenant, request_id):
    path = directory(tenant) / (str(UUID(str(request_id))) + '.json')
    try:
        if path.stat().st_size > 32000:
            raise HTTPException(422, 'Заявка Codex повреждена')
        value = json.loads(path.read_text())
        if not isinstance(value, dict) or value.get('request_id') != str(request_id) or not isinstance(value.get('input'), dict) or not isinstance(value.get('fingerprint'), str) or not isinstance(value.get('prompt'), str):
            raise HTTPException(422, 'Заявка Codex повреждена')
        parameters = value['input']
        if not isinstance(parameters.get('sku_id'), str) or type(parameters.get('sku_version')) is not int or parameters.get('request_id') != str(request_id):
            raise HTTPException(422, 'Заявка Codex повреждена')
        return value
    except FileNotFoundError:
        raise HTTPException(404, 'Заявка Codex не найдена в вашей организации') from None
    except (ValueError, UnicodeError):
        raise HTTPException(422, 'Заявка Codex повреждена') from None


def recent(tenant, sku_id, limit=10):
    """Latest manifests of one product; `sku_id=None` reads every product (E26 tenant-wide queue)."""
    folder = directory(tenant)
    # This is a local demo bridge; inspect only the latest 200 small manifests.
    files = heapq.nlargest(200, folder.glob('*.json'), key=lambda path: path.stat().st_mtime_ns)
    result = []
    for path in files:
        try:
            value = read(tenant, UUID(path.stem))
        except (HTTPException, ValueError):
            continue
        if sku_id is None or value['input'].get('sku_id') == sku_id:
            result.append(value)
            if len(result) == limit:
                break
    return result


def create(tenant, request_id, value):
    folder = directory(tenant)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (str(UUID(str(request_id))) + '.json')
    temporary = folder / ('.' + str(uuid4()) + '.tmp')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        try:
            # Link atomically without overwriting a concurrently created request.
            os.link(temporary, path)
        except FileExistsError:
            existing = read(tenant, request_id)
            if existing['fingerprint'] != value['fingerprint']:
                raise HTTPException(409, 'Заявка уже существует с другим заданием')
            return existing
        return value
    finally:
        temporary.unlink(missing_ok=True)
