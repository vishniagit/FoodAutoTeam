"""Read 1C Client Bank exchange files without exposing input in parser errors."""
import re
from collections import Counter
from decimal import Decimal, InvalidOperation

from .cash_import import digest, normalize, serial_date

ACCOUNT = re.compile(r'[0-9]{20}')
MAX_OPERATIONS = 20_000
BANK_NUMBER = re.compile(r'(?<!\d)\d(?:[ \u00a0-]?\d){19}(?!\d)')


def mask(number):
    return '•••• ' + number[-4:] if number else None


def redact(value):
    return BANK_NUMBER.sub(lambda match: mask(re.sub(r'\D', '', match[0])), value)


def amount(value):
    try:
        result = Decimal(re.sub(r'[\s\u00a0]', '', str(value)).replace(',', '.'))
        if not result.is_finite() or abs(result) >= Decimal('1e16') or result != result.quantize(Decimal('.01')):
            raise ValueError
        return result
    except (InvalidOperation, ValueError):
        raise ValueError('Некорректная сумма') from None


def operation(line, number, day, value, account, direction, name='', inn='', counter_account='', purpose='', *, identity_account=None):
    if not ACCOUNT.fullmatch(account):
        raise ValueError('Укажите 20 цифр номера счёта компании')
    if counter_account and not ACCOUNT.fullmatch(counter_account):
        raise ValueError('Неверный номер счёта контрагента')
    if not number or len(number) > 100:
        raise ValueError('Укажите номер платёжного документа')
    if not name or len(name) > 300:
        raise ValueError('Укажите контрагента')
    if inn and not re.fullmatch(r'(?:[0-9]{10}|[0-9]{12})', inn):
        raise ValueError('Неверный ИНН контрагента')
    if direction not in ('in', 'out'):
        raise ValueError('Укажите приход или расход')
    paid_on = serial_date(day)
    total = amount(value)
    if total <= 0:
        raise ValueError('Сумма должна быть положительной')
    bank_key = digest([account, direction, str(paid_on), f'{total:.2f}', number,
                       counter_account or identity_account or inn or normalize(name)])
    return dict(line=line, number=redact(number), day=str(paid_on), amount=f'{total:.2f}',
                account=account, direction=direction, counterparty=redact(name), inn=inn,
                counter_account=counter_account, purpose=redact(purpose)[:500], bank_key=bank_key)


def document(line, fields, accounts):
    payer = fields.get('ПлательщикСчет', fields.get('ПлательщикРасчСчет', ''))
    payee = fields.get('ПолучательСчет', fields.get('ПолучательРасчСчет', ''))
    if not ACCOUNT.fullmatch(payer) or not ACCOUNT.fullmatch(payee):
        raise ValueError('Укажите счета плательщика и получателя')
    if not fields.get('Дата') or not fields.get('Сумма'):
        raise ValueError('Укажите дату и сумму документа')
    debit = fields.get('ДатаСписано')
    credit = fields.get('ДатаПоступило')
    sides = [('out', payer, payee, 'Получатель', debit), ('in', payee, payer, 'Плательщик', credit)]
    # A transfer may be exported by both banks. A leg belongs to this file only
    # when the section or the debit/credit date identifies it.
    eligible = [side for side in sides if side[1] in accounts]
    if not eligible:
        raise ValueError('Счёт документа отсутствует в секциях расчётных счетов')
    if debit or credit:
        eligible = [side for side in eligible if side[4]]
    if not eligible:
        raise ValueError('Не найдена дата движения по счёту из выписки')
    result = []
    for direction, account, other, party, paid_on in eligible:
        name = fields.get(party) or fields.get(party + '1') or fields.get(party + '2') or ''
        result.append(operation(line, fields.get('Номер', ''), paid_on or fields['Дата'], fields['Сумма'],
                                account, direction, name, fields.get(party + 'ИНН', ''), other,
                                fields.get('НазначениеПлатежа', '')))
    return result


def read(content):
    try:
        decoded = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        try:
            decoded = content.decode('cp1251')
        except UnicodeDecodeError:
            raise ValueError('Файл должен быть в UTF-8 или Windows-1251') from None
    lines = decoded.splitlines()
    if not lines or lines[0].strip() != '1CClientBankExchange' or '\x00' in decoded:
        raise ValueError('Загрузите текстовую выписку в формате 1С')
    sections = {}
    documents = []
    header = {}
    kind = None
    ended = False
    for line, raw in enumerate(lines[1:], 2):
        value = raw.strip()
        if not value:
            continue
        if ended:
            raise ValueError('После конца файла есть данные')
        key, sep, payload = value.partition('=')
        if key in ('СекцияРасчСчет', 'СекцияДокумент'):
            if kind:
                raise ValueError('Одна из секций выписки не закрыта')
            kind, fields, start = key, {}, line
        elif key in ('КонецРасчСчет', 'КонецДокумента'):
            if key != {'СекцияРасчСчет': 'КонецРасчСчет', 'СекцияДокумент': 'КонецДокумента'}.get(kind):
                raise ValueError('Неверный конец секции выписки')
            if kind == 'СекцияРасчСчет':
                number = fields.get('РасчСчет', '')
                if not ACCOUNT.fullmatch(number):
                    raise ValueError('В секции счёта нужен номер из 20 цифр')
                try:
                    opening = (str(serial_date(fields.get('ДатаНачала') or header['ДатаНачала'])),
                               str(amount(fields['НачальныйОстаток'])))
                except (KeyError, ValueError):
                    opening = None
                if number not in sections or opening and (not sections[number] or opening[0] < sections[number][0]):
                    sections[number] = opening
            else:
                documents.append((start, fields))
                if len(documents) > MAX_OPERATIONS:
                    raise ValueError('Разбейте выписку на файлы до 20 000 документов')
            kind = None
        elif key == 'КонецФайла' and not kind:
            ended = True
        elif not sep:
            raise ValueError('Не удалось прочитать строку выписки')
        elif kind:
            fields[key] = payload.strip()
        else:
            header[key] = payload.strip()
    if kind or not ended or not sections:
        raise ValueError('Выписка обрезана или не содержит секций расчётных счетов')
    operations, errors = [], []
    for line, fields in documents:
        try:
            operations.extend(document(line, fields, sections))
        except ValueError as exc:
            errors.append(dict(line=line, reason=str(exc)))
    return operations, errors, sections


def tabular(rows, invalid_lines):
    operations, issues = [], []
    for line, row in rows:
        if line in invalid_lines:
            continue
        try:
            direction = normalize(row.get('direction'))
            signed = amount(row.get('amount'))
            directions = {'расход': 'out', 'списание': 'out', 'out': 'out', 'дебет': 'out',
                          'приход': 'in', 'поступление': 'in', 'in': 'in', 'кредит': 'in'}
            operations.append(operation(line, row.get('number', ''), row.get('date', ''), abs(signed),
                row.get('account', ''), directions.get(direction, '') if direction else ('in' if signed > 0 else 'out'),
                row.get('counterparty', ''), row.get('inn', ''), row.get('counter_account', ''), row.get('purpose', '')))
        except ValueError as exc:
            issues.append(dict(line=line, reason=str(exc)))
    return operations, issues


def source_keys(operations):
    occurrences = Counter()
    for item in operations:
        bank_key = item['bank_key']
        occurrences[bank_key] += 1
        yield digest(['bank_statement', bank_key, occurrences[bank_key]])
