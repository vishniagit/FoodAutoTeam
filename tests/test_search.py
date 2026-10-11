import os
import pytest
from sqlalchemy import create_engine, literal, select
from sqlalchemy.orm import Session
from apps.api.services.search import contains_text


@pytest.fixture(params=['sqlite','postgresql'])
def search_db(request):
    if request.param=='postgresql':
        url=os.getenv('TEST_DATABASE_URL')
        if not url:pytest.skip('TEST_DATABASE_URL is not configured')
    else:url='sqlite://'
    engine=create_engine(url)
    try:
        with Session(engine) as db:yield db
    finally:engine.dispose()


@pytest.mark.parametrize('text,term,expected',[
    ('Гранола с Миндалём','МИНДАЛЁМ',True),
    ('Brand 50%_/','50%_/',True),
    ('Brand 500X/','50%_/',False),
    ('SKU-LOWER','sku-lower',True),
    (None,'missing',False),
])
def test_literal_case_search_on_supported_databases(search_db,text,term,expected):
    predicate=contains_text(search_db,(literal(text),),term)
    assert bool(search_db.scalar(select(predicate))) is expected
