"""Versioned import, signed ledger, P&L, cash forecast and reconciliation."""
from fastapi import APIRouter

router = APIRouter(prefix='/ledger', tags=['finance'])
ARTICLES = {'revenue': 'Выручка', 'returns': 'Возвраты', 'commission': 'Комиссия', 'logistics': 'Логистика', 'storage': 'Хранение', 'penalty': 'Штрафы', 'ads': 'Реклама', 'cost': 'Себестоимость на дату продажи', 'compensation': 'Компенсации', 'other': 'Прочее'}
