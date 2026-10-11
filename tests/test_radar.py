from copy import deepcopy
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
import pytest
from apps.api.main import app
from apps.api.security import actor, ROLES, PERMISSIONS
from apps.api.radar_models import RadarConfig
from apps.api.domains.radar import assess, defaults
from apps.api.workspace_models import Idea
from test_api import client, login


def create_idea(client, title='Идея для радара', components=None):
    response = client.post('/ideas', json={'title':title,'concept':'Тест ручного скоринга','price':'100','cost':'20','components':components if components is not None else {key:'0.5' for key in defaults()}})
    assert response.status_code == 201, response.text
    return response.json()


def config_body(client):
    data = client.get('/ideas/radar/config').json()
    return {key:data[key] for key in ('version','factors')}


def test_radar_default_matches_complete_legacy_and_preserves_idea(client):
    login(client)
    idea = create_idea(client)
    before = client.get('/ideas').json()
    result = client.get('/ideas/radar').json()
    row = next(r for r in result['rows'] if r['id']==idea['id'])
    assert row['score']==idea['score']=='40.00'
    assert row['rank']==1
    assert sum((Decimal(part['contribution']) for part in row['breakdown']), Decimal(0))==Decimal('40')
    assert client.get('/ideas').json()==before
    assert result['config']['version']==0
    with Session(app.state.engine) as db:
        assert not db.scalar(select(RadarConfig))


def test_missing_evidence_is_not_zero_and_ties_share_rank(client):
    login(client)
    a=create_idea(client, 'А одинаковая')
    b=create_idea(client, 'Б одинаковая')
    c=create_idea(client, 'В низкая', {key:'0' for key in defaults()})
    d=create_idea(client, 'Г неизвестная', {'fit':'1'})
    rows={r['id']:r for r in client.get('/ideas/radar').json()['rows']}
    assert rows[a['id']]['rank']==rows[b['id']]['rank']==1
    assert rows[c['id']]['rank']==3
    unknown=rows[d['id']]
    assert unknown['score'] is None and unknown['rank'] is None
    assert unknown['known_contribution']=='25.00' and len(unknown['missing'])==5
    assert next(part for part in unknown['breakdown'] if part['key']=='social')['contribution'] is None


def test_config_cas_normalization_clamp_audit_and_unchanged_ideas(client):
    login(client)
    idea=create_idea(client,components={key:'0.1' for key in defaults()})
    before=client.get('/ideas').json()
    body=config_body(client)
    body['factors']['fit']={'weight':'50','minimum':'0.2','maximum':'0.8'}
    assert client.put('/ideas/radar/config',json=body).json()['version']==1
    assert client.put('/ideas/radar/config',json=body).status_code==409
    body['version']=1
    body['factors']['social']={'weight':'10','minimum':'0','maximum':'0.05'}
    assert client.put('/ideas/radar/config',json=body).json()['version']==2
    row=next(r for r in client.get('/ideas/radar').json()['rows'] if r['id']==idea['id'])
    parts={part['key']:part for part in row['breakdown']}
    assert parts['fit']['normalized']=='0' and parts['fit']['clamped']
    assert parts['social']['normalized']=='1' and parts['social']['contribution']=='10.00'
    assert row['score']=='14.00'
    assert client.get('/ideas').json()==before
    assert any(r['action']=='radar.config_saved' for r in client.get('/audit').json())


@pytest.mark.parametrize('change', ['zero_sum','positive_risk','negative_growth','equal_bounds','missing_key','unknown_key','nan','precision'])
def test_config_invalid_has_no_side_effect(client,change):
    login(client);body=config_body(client)
    if change=='zero_sum':
        for key in defaults():body['factors'][key]['weight']='0'
    elif change=='positive_risk':body['factors']['season_risk']['weight']='1'
    elif change=='negative_growth':body['factors']['demand_growth']['weight']='-1'
    elif change=='equal_bounds':body['factors']['fit']['minimum']='1'
    elif change=='missing_key':body['factors'].pop('fit')
    elif change=='unknown_key':body['factors']['mystery']=deepcopy(body['factors']['fit'])
    elif change=='nan':body['factors']['fit']['weight']='NaN'
    elif change=='precision':body['factors']['fit']['weight']='0.1234567'
    assert client.put('/ideas/radar/config',json=body).status_code==422
    assert client.get('/ideas/radar/config').json()['version']==0


@pytest.mark.parametrize('role', ROLES)
def test_radar_permissions(client,role):
    login(client);body=config_body(client)
    login(client,role)
    assert client.get('/ideas/radar').status_code==(200 if 'ideas.read' in PERMISSIONS[role] else 403)
    assert client.get('/ideas/radar/config').status_code==(200 if 'ideas.read' in PERMISSIONS[role] else 403)
    assert client.put('/ideas/radar/config',json=body).status_code==(200 if role in {'head','admin','product_manager'} else 403)


def test_radar_tenant_configuration_and_rows_isolation(client):
    login(client);create_idea(client)
    body=config_body(client);body['factors']['fit']['weight']='90'
    assert client.put('/ideas/radar/config',json=body).status_code==200
    app.dependency_overrides[actor]=lambda:{'id':'other-user','tenant_id':'other-tenant','roles':['head'],'demo':True}
    assert client.get('/ideas/radar/config').json()['version']==0
    assert client.get('/ideas/radar').json()['rows']==[]
    assert client.put('/ideas/radar/config',json={'version':0,'factors':defaults()}).status_code==200
    app.dependency_overrides.clear()
    assert client.get('/ideas/radar/config').json()['factors']['fit']['weight']=='90'


def test_corrupt_manual_data_is_unknown_not_crash():
    idea=Idea(id='x',tenant_id='t',title='Повреждённая запись',status='draft',version=1,components={key:'0.5' for key in defaults()})
    for invalid in ('NaN','Infinity','bad','1.1',None,{},True):
        idea.components['fit']=invalid
        row=assess(idea, defaults())
        assert row['score'] is None and 'fit' in row['missing']


def test_decimal_rounds_each_contribution_half_even_before_sum():
    idea=Idea(id='x',tenant_id='t',title='Точная арифметика',status='draft',version=1,components={key:'0.005' for key in defaults()})
    factors=defaults()
    for key in factors:
        factors[key]['weight']='1' if key!='season_risk' else '-1'
    row=assess(idea,factors)
    assert row['score']=='0.00'  # Six half-cent contributions each round to even zero.
    idea.components['fit']='0.015'
    assert assess(idea,factors)['score']=='0.02'
