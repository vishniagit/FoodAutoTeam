"""Safe deployment readiness, never a paid check or a business acceptance."""
import json
import os
from pathlib import Path
from .packaging_ai import configured as image_configured
from .discovery_provider import configuration as search_configuration
from ..security import demo_enabled

ROOT=Path(__file__).resolve().parents[3]


def latest(directory,pattern):
    for path in sorted(directory.glob(pattern),reverse=True)[:30]:
        try:
            value=json.loads(path.read_text())
            if isinstance(value,dict): return value
        except (OSError,ValueError): continue
    return {}


def overview(user):
    backup=latest(ROOT/'artifacts/backups/postgresql','*.dump.json')
    reports=[]
    for path in (ROOT/'artifacts/backups/verification').glob('*/result.json'):
        try:
            result=json.loads(path.read_text())
            if result.get('status')=='passed' and result.get('data_restored') and result.get('stopped'): reports.append(result)
        except (OSError,ValueError,AttributeError): continue
    restored=max(reports,key=lambda item:item.get('finished_at',''),default={})
    return {'ai':{'image_configured':image_configured(user['tenant_id']),
        'search_configured':search_configuration(user['tenant_id'])[0],
        'demo_bridge_available':demo_enabled() and bool(user.get('demo')),
        'budget_approved':False,'manual_search_href':'/products/discovery','manual_design_href':'/products/design'},
        'backup':{'latest_created_at':backup.get('created_at'),'archive_readable':bool(backup.get('archive_readable')),
            'restore_verified_at':restored.get('finished_at'),'restored_tables':restored.get('tables'),
            'offsite_verified':False,'needs':['Внешнее место хранения и срок хранения.',
                'Ответственный и канал сообщений о сбоях.', 'Допустимая потеря данных и время восстановления.']},
        'data_lifecycle':{'deletion_enabled':False,'scope_approved':False,
            'needs':['Категории данных и организации.','Срок хранения и основания исключений для истории и копий.',
                     'Ответственный за согласование запроса и проверку результата.']},
        'external_checks_run':False}
