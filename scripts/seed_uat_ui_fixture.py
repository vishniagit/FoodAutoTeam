"""Synthetic browser fixture in a new copy; never writes the live demo DB."""
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from apps.api.domains import process_maps, process_uat_workspace
from apps.api.security import actor
from apps.api.services.process_maps import MODEL
from scripts.backup import backup


def main():
    root = Path(__file__).resolve().parents[1]
    destination = root / '.tools/ui-fixtures/slimteam-v36-ui.db'
    backup(root / 'slimteam.db', destination)  # Refuses existing destinations.
    engine = create_engine('sqlite:///' + destination.as_posix())
    application = FastAPI()
    application.state.engine = engine
    application.include_router(process_maps.router)
    application.include_router(process_uat_workspace.router)
    user = {'id': 'synthetic:ui-fixture', 'tenant_id': 'demo', 'roles': ['head'], 'demo': True}
    application.dependency_overrides[actor] = lambda: user
    xml = f'<b:definitions xmlns:b="{MODEL}"><b:process id="fixture_process"><b:laneSet id="fixture_lanes"><b:lane id="fixture_lane"><b:flowNodeRef>fixture_step</b:flowNodeRef></b:lane></b:laneSet><b:userTask id="fixture_step" name="Synthetic UI step"/></b:process></b:definitions>'
    try:
        with TestClient(application) as client:
            response = client.post('/process-maps', json={
                'title': 'СИНТЕТИЧЕСКАЯ КАРТА · только UI-тест', 'xml': xml,
                'source_note': 'Отдельная копия БД. Процесс компании не передан и не утверждён.',
                'lane_roles': {'fixture_lane': 'buyer'},
                'mappings': [{'node_id': 'fixture_step', 'task_type_code': 'rfq_followup'}],
                'idempotency_key': str(uuid4())})
            assert response.status_code == 201, response.status_code
            source = response.json()['map']
            response = client.post('/process-uat/plans', json={
                'map_id': source['id'], 'map_number': source['current_version'], 'map_head_version': source['version'],
                'role': 'buyer', 'title': 'СИНТЕТИЧЕСКИЙ ПЛАН · только UI-тест',
                'source_note': 'Тестовое отображение на копии. Приёмка компании не выполнялась.',
                'idempotency_key': str(uuid4()),
                'scenarios': [{'case_id': 'fixture-case-' + str(index), 'node_id': 'fixture_step',
                    'action': 'Показать тестовый сценарий в локальном интерфейсе',
                    'expected_outcome': 'Интерфейс показывает источник и ручной статус',
                    'source_note': 'Синтетические сведения для UI-теста',
                    'prompt_source_ref': 'Синтетическая ручная ссылка; внешний промпт не проверен'} for index in range(1, 6)]})
            assert response.status_code == 201, response.status_code
            plan = response.json()
            user['roles'] = ['buyer']
            response = client.post('/process-uat/plans/' + plan['id'] + '/attest', json={
                'case_id': 'fixture-case-1', 'verdict': 'not_checked',
                'observation': 'Только синтетический UI-тест. Сценарий компании не проверялся.',
                'source_note': 'Локальная копия данных для отображения истории',
                'observed_at': datetime.now(timezone.utc).isoformat(), 'expected_sequence': 0,
                'expected_plan_hash': plan['plan_fingerprint'], 'idempotency_key': str(uuid4())})
            assert response.status_code == 201, response.status_code
        print('Synthetic UI fixture prepared in a separate copied DB; live data unchanged.')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
