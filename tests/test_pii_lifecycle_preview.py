from apps.api.models import TaskDependency, TaskMention, TaskTelegramDelivery
"""Synthetic metadata inventories; no live payloads or destructive actions."""
import json
from datetime import datetime, timezone
import os
from uuid import uuid4
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session
from apps.api.models import Base, Task
from apps.api.workspace_models import Customer, Deal, CRMActivity, Review, Idea
from apps.api.buyer_conversation_models import BuyerThread, BuyerMessage, BuyerThreadEvent
from apps.api.review_analysis_models import ReviewAnalysis, ReviewIdeaLink
from apps.api.services.pii_scrubbing import scrub
from apps.api.security import actor, db_session

HEAD = {'id': 'test-head', 'tenant_id': 'test', 'roles': ['head']}
NOW = datetime(2026, 10, 6, 12, tzinfo=timezone.utc)
TABLES = [model.__table__ for model in (Task, TaskDependency, TaskMention, TaskTelegramDelivery, Customer, Deal, CRMActivity, Review, Idea,
          BuyerThread, BuyerMessage, BuyerThreadEvent, ReviewAnalysis, ReviewIdeaLink)]


@pytest.mark.parametrize('input_text,category,mask', [
    ('Письмо abc+test@example.com', 'email', '[EMAIL]'),
    ('Телефон +7 (999) 123-45-67', 'phone', '[PHONE]'),
    ('ФИО: Иванов Иван Иванович', 'labelled_name', '[NAME]'),
    ('имя покупателя: Ёлкина Анна', 'labelled_name', '[NAME]'),
    ('Адрес доставки: г. Казань, ул. Лесная, дом 1', 'labelled_address', '[ADDRESS]'),
    ('номер заказа: ORDER-123', 'labelled_order', '[ORDER]'),
    ('Паспорт серия 12 34 номер 123456', 'labelled_passport', '[PASSPORT]'),
])
def test_known_patterns_are_bounded_masks(input_text, category, mask):
    result = scrub(input_text)
    assert mask in result.text and dict(result.counts)[category] == 1
    assert result.data_class == 'pd' and not result.coverage_verified and not result.reversible
    assert scrub(result.text).text == result.text


@pytest.mark.parametrize('value', ['Иван Чай 100 грамм', 'Адресный уход для кожи', 'Заказной набор 12345', 'SKU 1234567890', 'Анна Иванова любит чай'])
def test_no_unlabelled_name_or_product_guesses(value):
    result = scrub(value)
    assert result.text == value and sum(dict(result.counts).values()) == 0


@pytest.mark.parametrize('value', [True, 1, None, 'x' * 32769], ids=['bool', 'integer', 'null', 'oversized'])
def test_scrubber_rejects_untyped_or_oversized_input(value):
    with pytest.raises(ValueError):
        scrub(value)
