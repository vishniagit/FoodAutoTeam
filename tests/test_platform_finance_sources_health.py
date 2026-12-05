from datetime import timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api.finance_source_models import FinancialLinkedSource
from apps.api.models import Base, now
from apps.api.services import finance_sources


def test_failing_sources_lists_only_lasting_failures_of_enabled_files():
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    at = now()
    with Session(engine) as db:
        assert finance_sources.failing_sources(db, 'fixture', at) is None
        def source(name, enabled, error, success):
            db.add(FinancialLinkedSource(tenant_id='fixture', document_id=name, url='https://example.invalid', name=name,
                owner_subject='fixture', owner_roles=['finance'], configuration={}, enabled=enabled,
                last_error_code=error, last_success_at=success))
        source('ДДС', True, '', at - timedelta(days=5))
        source('Свежая ошибка', True, 'invalid_workbook', at - timedelta(hours=3))
        source('Выключен', False, 'invalid_workbook', None)
        source('ЮНИТ', True, 'invalid_workbook', at - timedelta(days=5))
        source('Без загрузок', True, 'download_failed', None)
        db.flush()
        assert sorted(finance_sources.failing_sources(db, 'fixture', at - timedelta(hours=24))) == ['Без загрузок', 'ЮНИТ']
        assert finance_sources.failing_sources(db, 'other', at) is None
    engine.dispose()
