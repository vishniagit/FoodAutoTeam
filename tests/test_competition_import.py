"""Competitor import previews, atomic writes, idempotency and source evidence."""
import base64
import csv
import io
from datetime import timedelta
from zipfile import ZipFile
import pytest
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Task,now
from apps.api.competition_models import CompetitionWatch as Watch,CompetitionObservation as Observation
from apps.api.marketplace_work_models import MarketplaceOffer as Offer
from apps.api.security import actor
from test_api import client,login
from test_competition import setup,create,observe


def row(**changes):
    return {'own_provider':'wb','own_sku':'A','provider':'ozon','seller':'Конкурент','url':'https://www.ozon.ru/product/123/',
            'region':'Москва','unit':'кг','own_quantity':'0,5','rival_quantity':'0,25','price':'100,00','own_price':'250,00',
            'available':'да','condition':'общедоступная','observed_at':(now()-timedelta(minutes=1)).isoformat(),**changes}


def counts():
    with Session(app.state.engine) as db:return tuple(db.scalar(select(func.count()).select_from(model)) for model in (Watch,Observation))


def test_signals_are_comparable(client,monkeypatch):
    own=setup(client,monkeypatch);watch=create(client,own['wb']).json()['id'];observe(client,watch)
    data=client.get('/v3/new-products/competition').json();record=next(r for r in data['items'] if r['provider']=='wb')
    assert 'competitor_cheaper' in [s['code'] for s in record['signals']]
