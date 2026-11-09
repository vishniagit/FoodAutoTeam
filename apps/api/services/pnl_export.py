"""P&L month and period exports: XLSX with numeric cells, PDF with an embedded Cyrillic font."""
from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from fastapi import HTTPException
from .sku_matrix import DOCREL, REL, SML

MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
STATUS = {'missing': 'Нет данных', 'partial': 'Частичные данные', 'complete': 'Расчёт полный', 'confirmed_zero': 'Ноль по правилам'}
# Style indexes in STYLES: 0 text, 1 bold, 2 money, 3 bold money, 4 percent, 5 bold percent.
STYLES = '''<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.00;-#,##0.00;0.00"/><numFmt numFmtId="165" formatCode="0.0%"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Arial"/></font><font><b/><sz val="11"/><name val="Arial"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>
<cellXfs count="6"><xf/><xf fontId="1" applyFont="1"/><xf numFmtId="164" applyNumberFormat="1"/><xf numFmtId="164" fontId="1" applyNumberFormat="1" applyFont="1"/>
<xf numFmtId="165" applyNumberFormat="1"/><xf numFmtId="165" fontId="1" applyNumberFormat="1" applyFont="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'''
LABELS = {'unknown': 'не подтверждён', 'payer': 'плательщик НДС', 'not_payer': 'не плательщик НДС', 'unconfirmed': 'не подтверждено',
          'journal_opex': 'отдельные расходы в журнале', 'included_in_cogs': 'включены в себестоимость', 'as_source': 'как в отчётах источников',
          'manual_adjusted': 'ручная корректировка по документу'}


def column(index):
    name = ''
    while index:
        index, rest = divmod(index-1, 26); name = chr(65+rest)+name
    return name


def sheet(rows, widths):
    """rows: lists of (value, style) or plain values; Decimal/int become numeric cells."""
    node = ET.Element('worksheet', xmlns=SML)
    cols = ET.SubElement(node, 'cols')
    for i, width in enumerate(widths, 1): ET.SubElement(cols, 'col', min=str(i), max=str(i), width=str(width), customWidth='1')
    data = ET.SubElement(node, 'sheetData')
    for r, values in enumerate(rows, 1):
        row = ET.SubElement(data, 'row', r=str(r))
        for c, item in enumerate(values, 1):
            value, style = item if isinstance(item, tuple) else (item, 0)
            if value is None or value == '': continue
            cell = ET.SubElement(row, 'c', r=f'{column(c)}{r}', s=str(style))
            if isinstance(value, Decimal): value += 0  # no "-0.00" from sign flips
            if isinstance(value, (Decimal, int)) and not isinstance(value, bool):
                ET.SubElement(cell, 'v').text = format(value, 'f') if isinstance(value, Decimal) else str(value)
            else:
                cell.set('t', 'inlineStr')
                text = ET.SubElement(ET.SubElement(cell, 'is'), 't', {'{http://www.w3.org/XML/1998/namespace}space': 'preserve'})
                text.text = ''.join(ch for ch in str(value) if ch in '\t\n\r' or ord(ch) >= 32)[:32000]
    return node


def package(sheets):
    types = ET.Element('Types', xmlns='http://schemas.openxmlformats.org/package/2006/content-types')
    ET.SubElement(types, 'Default', Extension='rels', ContentType='application/vnd.openxmlformats-package.relationships+xml')
    ET.SubElement(types, 'Default', Extension='xml', ContentType='application/xml')
    ET.SubElement(types, 'Override', PartName='/xl/workbook.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
    ET.SubElement(types, 'Override', PartName='/xl/styles.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml')
    root = ET.Element('Relationships', xmlns=REL)
    ET.SubElement(root, 'Relationship', Id='rId1', Type=DOCREL+'/officeDocument', Target='xl/workbook.xml')
    book = ET.Element('workbook', {'xmlns': SML, 'xmlns:r': DOCREL}); nodes = ET.SubElement(book, 'sheets')
    relations = ET.Element('Relationships', xmlns=REL)
    parts = {'[Content_Types].xml': types, '_rels/.rels': root, 'xl/workbook.xml': book, 'xl/_rels/workbook.xml.rels': relations}
    for i, (name, rows, widths) in enumerate(sheets, 1):
        ET.SubElement(nodes, 'sheet', name=name[:31], sheetId=str(i), attrib={'r:id': f'rId{i}'})
        ET.SubElement(relations, 'Relationship', Id=f'rId{i}', Type=DOCREL+'/worksheet', Target=f'worksheets/sheet{i}.xml')
        ET.SubElement(types, 'Override', PartName=f'/xl/worksheets/sheet{i}.xml', ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
        parts[f'xl/worksheets/sheet{i}.xml'] = sheet(rows, widths)
    ET.SubElement(relations, 'Relationship', Id=f'rId{len(sheets)+1}', Type=DOCREL+'/styles', Target='styles.xml')
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        def write(name, payload):
            entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0)); entry.compress_type = ZIP_DEFLATED
            archive.writestr(entry, payload)
        for name, node in parts.items(): write(name, ET.tostring(node, encoding='utf-8', xml_declaration=True))
        write('xl/styles.xml', STYLES.encode())
    return stream.getvalue()


def number(value): return Decimal(value) if value is not None else None


def total_value(total):
    """Confirmed amount, or the preliminary sum of filled rows marked as such."""
    if total['amount'] is not None: return Decimal(total['amount']), 'Расчёт полный'
    if total.get('known_count') and total.get('draft_amount') is not None: return Decimal(total['draft_amount']), 'Предварительно'
    return None, 'Нет данных'


def ordered(report):
    """Rows and totals in the report layout, with signed amounts (expenses negative)."""
    rows = {r['code']: r for r in report['rows']}; totals = {t['key']: t for t in report['totals']}
    layout = report.get('layout') or []
    result = []
    for item in layout:
        if item['kind'] == 'total':
            total = totals[item['code']]; value, state = total_value(total)
            result.append({'kind': 'total', 'label': total['label'], 'amount': value, 'plan': number(total.get('plan')), 'state': state, 'note': ''})
            continue
        row = rows.get(item['code'])
        if not row: continue
        for line in [row, *[r for r in report['rows'] if r.get('parent_code') == row['code']]]:
            value = Decimal(line['amount'])*line['sign'] if line['amount'] is not None else None
            plan = Decimal(line['plan'])*line['sign'] if line.get('plan') is not None else None
            detail = line.get('parent_code') and not line.get('contributing')
            note = line['manual']['source_note'] if line['manual']['mode'] != 'auto' else line['auto'].get('source', '')
            state = STATUS.get(line.get('status'), '')
            if line['manual']['mode'] != 'auto' and line['manual']['verified'] and line['complete']:
                state = 'Ноль подтверждён' if line['amount'] is not None and Decimal(line['amount']) == 0 else 'Подтверждено вручную'
            result.append({'kind': 'detail' if detail else 'row', 'label': ('  в т. ч. ' if detail else '  ' if line.get('parent_code') else '')+line['label'],
                           'amount': value, 'plan': plan, 'state': state, 'note': note})
    return result


def revenue(report):
    total = next((t for t in report['totals'] if t['key'] == 'net_revenue'), None)
    value, _ = total_value(total) if total else (None, '')
    return value if value and value > 0 else None


def readiness_evidence(report):
    checks = report.get('readiness')
    if not checks: return []
    rows = [['Состояние данных', checks['conclusion']]]
    rows += [[label, checks[key]['label']] for key, label in (
        ('sources', 'Загрузки'), ('review', 'Проверка заполнения'), ('reconciliation', 'Сверка'), ('closure', 'Закрытие'))]
    rows += [['Внутренний контроль', checks['reconciliation']['internal']['label']],
             ['Внешний документ', checks['reconciliation']['external']['label']]]
    if report['status'] != 'closed':
        bank = checks['bank']
        rows += [['Импорт выписки', bank['last_imported_at'] or 'нет применённого импорта'],
                 ['Последняя операция в файле', bank['statement_last_operation_on'] or 'неизвестна'],
                 ['Полнота банковского периода', bank['verified_through'] or 'не подтверждена']]
    return rows


def month_workbook(report):
    base = revenue(report)
    head = [[('P&L за '+report['month'], 1)], ['Период', report['since']+' — '+report['until']],
            ['Статус', 'Закрыт' if report['status'] == 'closed' else 'Черновик'], ['Версия', report['version']], ['Данные на', report['as_of']],
            ['Знаки', 'Доходы со знаком «+», расходы со знаком «−». Предварительные итоги — только по заполненным строкам.'], []]
    table = [[(h, 1) for h in ('Статья', 'Сумма, ₽', '% выручки', 'План, ₽', 'Отклонение, ₽', 'Статус', 'Источник или основание')]]
    for line in ordered(report):
        bold = line['kind'] == 'total'
        share = (line['amount']/base).quantize(Decimal('.0001')) if base and line['amount'] is not None else None
        diff = line['amount']-line['plan'] if line['amount'] is not None and line['plan'] is not None else None
        table.append([(line['label'], 1 if bold else 0), (line['amount'], 3 if bold else 2), (share, 5 if bold else 4),
                      (line['plan'], 3 if bold else 2), (diff, 3 if bold else 2), line['state'], line['note']])
    sheets = [('P&L', head+table, [44, 18, 12, 18, 18, 18, 60])]
    channels = report.get('channels')
    if channels and channels['accounts']:
        accounts = channels['accounts']
        rows = [[(h, 1) for h in ('Статья', *[a['label'] for a in accounts], 'Не распределено', 'Итого')]]
        for line in channels['rows']:
            rows.append([line['label'], *[number(line['values'].get(a['id'])) and number(line['values'][a['id']])*line['sign'] for a in accounts],
                         number(line['unallocated']) and number(line['unallocated'])*line['sign'], number(line['amount']) and number(line['amount'])*line['sign']])
        rows.append([('Результат распределённых строк', 1), *[(number(channels['result'].get(a['id'])), 3) for a in accounts]])
        rows += [[], [channels['note']]]
        if channels.get('missing'): rows.append(['Без разбивки по площадкам: '+', '.join(channels['missing'])])
        for row in rows[1:len(channels['rows'])+1]:
            for i in range(1, len(row)): row[i] = (row[i], 2)
        sheets.append(('По площадкам', rows, [44, *[20]*len(accounts), 18, 18]))
    basis = [[('Параметр', 1), ('Значение', 1)]]
    settings = report['settings']
    basis += [['Налоговый режим', settings.get('tax_regime') or 'не указан'], ['Статус НДС', LABELS.get(settings.get('vat_status'), settings.get('vat_status'))],
              ['Доставка и фулфилмент', LABELS.get(settings.get('delivery_treatment'), settings.get('delivery_treatment'))],
              ['Самовыкупы', LABELS.get(settings.get('self_buyouts'), settings.get('self_buyouts'))],
              ['Метод себестоимости', report.get('cost_method', '')], ['Примечание', settings.get('accounting_note', '')], []]
    basis += readiness_evidence(report) + [[]]
    basis.append([('Что мешает закрытию', 1)]); basis += [[b['title']] for b in report.get('blockers', [])] or [['Нет']]
    basis += [[], [('Полнота загрузок', 1)]]+[[q['label'], ('Текущий месяц' if q.get('state') == 'current_partial' else 'Полнота по правилам' if q['complete'] else 'Проверить')+' · '+q['description']] for q in report.get('quality', [])]
    if report.get('attachments'):
        labels = {r['code']: r['label'] for r in report['rows']}
        basis += [[], [('Документы', 1)]]+[[labels.get(a['code'], a['code']), a['file_name']] for a in report['attachments']]
    sheets.append(('Основание', basis, [36, 90]))
    return package(sheets)


def period_workbook(data):
    months = data['months']
    header = [(h, 1) for h in ('Статья', *[m['month']+(' (закрыт)' if m['status'] == 'closed' else '') for m in months], 'Итого')]
    rows = [[('P&L по месяцам '+data['since']+' — '+data['until'], 1)], ['Доходы «+», расходы «−». Неподтверждённые итоги — предварительные, по заполненным строкам.'], [], header]
    def signed(value, sign): return number(value)*sign if value is not None else None
    for row in data['rows']:
        cells = [signed((m['rows'].get(row['code']) or {}).get('amount'), row['sign']) for m in months]
        rows.append([row['label'], *[(c, 2) for c in cells], (signed(data['total']['rows'][row['code']]['draft_amount'], row['sign']), 2)])
    for stage in data['stages']:
        cells = []
        for m in months:
            total = m['totals'].get(stage['key'])
            cells.append(total_value(total)[0] if total else None)
        total = data['total']['totals'][stage['key']]
        rows.append([(stage['label'], 1), *[(c, 3) for c in cells], (number(total['draft_amount']), 3)])
    sheets = [('Динамика', rows, [44, *[16]*len(months), 18])]
    evidence = [[('Месяц', 1), ('Проверка', 1), ('Состояние', 1)]]
    for month in months:
        for label, value in readiness_evidence(month): evidence.append([month['month'], label, value])
    if len(evidence) > 1: sheets.append(('Готовность', evidence, [16, 34, 90]))
    return package(sheets)


def money_text(value):
    if value is None: return '—'
    text = f'{abs(value):,.2f}'.replace(',', ' ').replace('.', ',')
    return ('−' if value < 0 and text != '0,00' else '')+text


def month_pdf(report):
    from pathlib import Path
    from .packaging_geometry import _FONT_LOCK
    try:
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.pagesizes import A4
    except ImportError:
        raise HTTPException(503, 'Экспорт PDF требует установленного ReportLab') from None
    font_path = Path(__file__).resolve().parents[3]/'assets'/'fonts'/'NotoSans-Regular.ttf'
    if not font_path.is_file(): raise HTTPException(503, 'Не установлен шрифт PDF с кириллицей')
    with _FONT_LOCK:
        if 'SlimTeamNoto' not in pdfmetrics.getRegisteredFontNames(): pdfmetrics.registerFont(TTFont('SlimTeamNoto', str(font_path)))
    glyphs = pdfmetrics.getFont('SlimTeamNoto').face.charToGlyph
    def safe(text): return ''.join(ch if ord(ch) in glyphs else '?' for ch in str(text))
    def fit(text, width, size):
        text = safe(text)
        while text and pdfmetrics.stringWidth(text, 'SlimTeamNoto', size) > width: text = text[:-2]+'…'
        return text
    out = BytesIO(); width, height = A4; canvas = Canvas(out, pagesize=A4, pageCompression=1)
    canvas.setTitle('P&L '+report['month']); margin = 40; y = height-margin; base = revenue(report)
    columns = [(margin, 'Статья', 'left', 230), (margin+330, 'Сумма, ₽', 'right', 95), (margin+385, '% выр.', 'right', 50),
               (margin+465, 'План, ₽', 'right', 75), (margin+472, 'Статус', 'left', 43)]
    def header():
        nonlocal y
        canvas.setFont('SlimTeamNoto', 9); canvas.setFillGray(.35)
        for x, label, align, _ in columns: (canvas.drawRightString if align == 'right' else canvas.drawString)(x, y, safe(label))
        canvas.setFillGray(0); y -= 6; canvas.setStrokeGray(.75); canvas.line(margin, y, width-margin, y); y -= 13
    canvas.setFont('SlimTeamNoto', 16); canvas.drawString(margin, y, safe('P&L за '+report['month'])); y -= 18
    canvas.setFont('SlimTeamNoto', 9); canvas.setFillGray(.35)
    canvas.drawString(margin, y, safe(f"{report['since']} — {report['until']} · {'закрыт' if report['status'] == 'closed' else 'черновик'} · версия {report['version']} · данные на {report['as_of']}")); y -= 12
    canvas.drawString(margin, y, safe('Доходы «+», расходы «−». «Предв.» — итог только по заполненным строкам.')); canvas.setFillGray(0); y -= 20
    canvas.setFont('SlimTeamNoto', 8)
    for label, value in readiness_evidence(report):
        canvas.drawString(margin, y, fit(label+': '+value, width-2*margin, 8)); y -= 11
    y -= 8
    header()
    for line in ordered(report):
        if y < margin+20:
            canvas.showPage(); y = height-margin; header()
        total = line['kind'] == 'total'
        if total:
            canvas.setFillGray(.93); canvas.rect(margin-4, y-4, width-2*margin+8, 15, stroke=0, fill=1); canvas.setFillGray(0)
        size = 9.5 if total else 9
        canvas.setFont('SlimTeamNoto', size)
        ratio = (line['amount']*100/base).quantize(Decimal('.1')) if base and line['amount'] is not None else None
        share = '' if ratio is None else ('−' if ratio < 0 else '')+f'{abs(ratio):.1f}'.replace('.', ',')
        state = {'Предварительно': 'Предв.', 'Подтверждено': '', 'Расчёт полный': 'Расчёт', 'Подтверждено вручную': 'Вручную', 'Частичные данные': 'Частично', 'Ноль подтверждён': 'Ноль', 'Ноль по правилам': 'Ноль'}.get(line['state'], line['state'])
        canvas.drawString(margin, y, fit(line['label'], 250, size))
        canvas.drawRightString(columns[1][0], y, safe(money_text(line['amount'])))
        canvas.drawRightString(columns[2][0], y, safe(share))
        canvas.drawRightString(columns[3][0], y, safe(money_text(line['plan']) if line['plan'] is not None else ''))
        canvas.setFont('SlimTeamNoto', 7); canvas.drawString(columns[4][0], y, fit(state, 43, 7))
        y -= 16 if total else 14
    blockers = report.get('blockers') or []
    if blockers and report['status'] != 'closed':
        y -= 8
        if y < margin+40: canvas.showPage(); y = height-margin
        canvas.setFont('SlimTeamNoto', 10); canvas.drawString(margin, y, safe('Не готово к закрытию:')); y -= 14; canvas.setFont('SlimTeamNoto', 8)
        for blocker in blockers[:30]:
            if y < margin: canvas.showPage(); y = height-margin; canvas.setFont('SlimTeamNoto', 8)
            canvas.drawString(margin, y, fit('• '+blocker['title'], width-2*margin, 8)); y -= 11
    canvas.save()
    return out.getvalue()
