"""Validation for the workbook format and catalog lifecycle reason dictionary."""
import json
import re

from fastapi import HTTPException


def unique_object(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError('Повтор поля в JSON')
    return values


def normalize_document(key, raw):
    try:
        if not isinstance(raw, str) or len(raw) > 60000:
            raise ValueError('Ожидается объект JSON до 60 000 символов')
        value = json.loads(raw, object_pairs_hook=unique_object)
        if not isinstance(value, dict):
            raise ValueError('Ожидается объект JSON')
        if key == 'catalog.matrix_workbook':
            from .catalog_matrix_workbook import workbook_format
            workbook_format(value)
        elif key == 'catalog.lifecycle_reasons':
            validate_reasons(value)
        elif key == 'channels.payout_cash_accounts':
            for account_id, cash_code in value.items():
                text(account_id, 120)
                text(cash_code, 100)
        else:
            raise ValueError('Неизвестный справочник')
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


def require_keys(value, allowed):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError('Неизвестные поля. Допустимые поля: ' + ', '.join(allowed))


def text(value, maximum=120):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or re.search(r'[\u0000-\u001f]', value):
        raise ValueError(f'Введите текст до {maximum} символов')
    return value.strip()


def aliases(value):
    if not isinstance(value, list) or len(value) > 30:
        raise ValueError('Укажите список до 30 синонимов')
    return [text(item) for item in value]


def validate_reasons(value):
    from .sku_lifecycle import REASONS
    if len(value) > 100:
        raise ValueError('Допустимо не более 100 записей причин')
    for code, entry in value.items():
        if not re.fullmatch(r'[a-z][a-z0-9_]{1,29}', code):
            raise ValueError(f'Недопустимый код причины: {code}')
        require_keys(entry, ('label', 'hidden', 'action', 'resume_days'))
        if code not in REASONS or 'label' in entry:
            text(entry.get('label'))
        if 'hidden' in entry and type(entry['hidden']) is not bool:
            raise ValueError('Видимость причины задаётся значением true или false')
        action, days = entry.get('action'), entry.get('resume_days')
        if action is not None and action not in ('paused', 'archived'):
            raise ValueError('Действие причины должно быть «пауза» или «архив»')
        if days is not None and (action != 'paused' or type(days) is not int or not 0 <= days <= 3650):
            raise ValueError('Срок возврата задаётся только для паузы, от 0 до 3650 дней')
