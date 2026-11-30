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


def config_body(client):
    data = client.get('/v3/new-products/radar').json()['config']
    return {key:data[key] for key in ('version','factors')}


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
    assert client.put('/v3/new-products/radar/config',json=body).status_code==422
    assert client.get('/v3/new-products/radar').json()['config']['version']==0


@pytest.mark.parametrize('role', ROLES)
def test_radar_permissions(client,role):
    login(client);body=config_body(client)
    login(client,role)
    assert client.get('/v3/new-products/radar').status_code==(200 if 'ideas.read' in PERMISSIONS[role] else 403)
    assert client.put('/v3/new-products/radar/config',json=body).status_code==(200 if role in {'head','admin','product_manager'} else 403)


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
