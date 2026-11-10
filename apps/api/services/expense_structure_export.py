"""Literal XLSX using the existing bounded OOXML worksheet writer."""
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZipInfo, ZIP_STORED
from .catalog_extended_export import _worksheet
from .sku_matrix import DOCREL, REL, SML


def workbook(report):
    planned = report.get('scenario', {}).get('mode') == 'plan'
    fields = [('label','Статья'),('group','Группа'),('amount','₽'),('share','% выручки'),('per_unit','₽ на шт.'),
              ('previous_share','Текущие условия, %' if planned else 'Предыдущий период, %'),('source','Источник'),('quality','Полнота')]
    rows = [{**r, 'quality':'полные данные' if r['complete'] else 'оценка / нет данных'} for r in report['rows']]
    rows.append({'label':'Осталось', 'amount':report['total']['profit_net'] or report['total']['profit_net_known'],
                 'quality':'неполный итог' if report['total']['profit_net'] is None else 'полный итог'})
    months = report.get('months', [])
    keys = {r['key']:r['label'] for m in months for r in m['rows']}
    matrix = [{'label':label, **{m['since']+'_'+field:next((r[field] for r in m['rows'] if r['key']==key),None)
               for m in months for field in ('amount','share')}} for key,label in keys.items()]
    matrix_fields = [('label','Статья')]+[(m['since']+'_'+field,m['since'][:7]+(' (неполный)' if m['partial'] else '')+suffix)
        for m in months for field,suffix in [('amount',', ₽'),('share',', %')]]
    basis = [{'key':'Режим','value':'Плановые расходы — расчётный сценарий' if planned else 'Текущие условия — отчёты площадок'},
             {'key':'Период','value':report['since']+' — '+report['until']},
             {'key':'Реклама','value':report['total']['ads_source']},
             *[{'key':q['key'],'value':q['title']} for q in report['quality']]]
    basis.append({'key':'Основание результата','value':'Зафиксированный срез P&L' if report.get('frozen') else 'Начисления источников до ручных корректировок P&L'})
    if report['total'].get('tax_payments_reference') is not None:
        basis.append({'key':'Налоговые платежи — справочно','value':report['total']['tax_payments_reference']+' ₽; не заменяют начисленный налог месяца'})
    bridge=report.get('pnl_bridge')
    if bridge:
        basis.extend([{'key':'P&L месяца','value':bridge['month']+' · '+bridge['status']},
            {'key':'Результат P&L','value':bridge['pnl_net_profit'] if bridge['pnl_net_profit'] is not None else 'Неполный расчёт'},
            {'key':'Переход к P&L','value':bridge['note']}])
        for row in bridge['rows']:
            basis.append({'key':'Ручная статья: '+row['label'],'value':
                'Источник: '+(row['automatic_amount'] if row['automatic_amount'] is not None else 'неизвестно')+
                '; P&L: '+(row['pnl_amount'] if row['pnl_amount'] is not None else 'неизвестно')+
                '; эффект: '+(row['manual_effect'] if row['manual_effect'] is not None else 'не определяется без суммы источника')})
    sheets = [('Структура',fields,rows),('Месяцы',matrix_fields,matrix),('Основание',[('key','Параметр'),('value','Значение')],basis)]
    types = ET.Element('Types',xmlns='http://schemas.openxmlformats.org/package/2006/content-types')
    ET.SubElement(types,'Default',Extension='rels',ContentType='application/vnd.openxmlformats-package.relationships+xml')
    ET.SubElement(types,'Default',Extension='xml',ContentType='application/xml')
    ET.SubElement(types,'Override',PartName='/xl/workbook.xml',ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
    root=ET.Element('Relationships',xmlns=REL)
    ET.SubElement(root,'Relationship',Id='rId1',Type=DOCREL+'/officeDocument',Target='xl/workbook.xml')
    book=ET.Element('workbook',{'xmlns':SML,'xmlns:r':DOCREL});nodes=ET.SubElement(book,'sheets')
    relations=ET.Element('Relationships',xmlns=REL)
    parts={'[Content_Types].xml':types,'_rels/.rels':root,'xl/workbook.xml':book,'xl/_rels/workbook.xml.rels':relations}
    budget=[0]
    for i,(name,columns,records) in enumerate(sheets,1):
        ET.SubElement(nodes,'sheet',name=name,sheetId=str(i),attrib={'r:id':f'rId{i}'})
        ET.SubElement(relations,'Relationship',Id=f'rId{i}',Type=DOCREL+'/worksheet',Target=f'worksheets/sheet{i}.xml')
        ET.SubElement(types,'Override',PartName=f'/xl/worksheets/sheet{i}.xml',ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
        parts[f'xl/worksheets/sheet{i}.xml']=_worksheet(columns,records,budget)
    stream=BytesIO()
    with ZipFile(stream,'w') as archive:
        for name,node in parts.items():
            entry=ZipInfo(name,date_time=(1980,1,1,0,0,0));entry.compress_type=ZIP_STORED
            archive.writestr(entry,ET.tostring(node,encoding='utf-8',xml_declaration=True))
    return stream.getvalue()
