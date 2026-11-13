"""Independent review regressions for financially meaningful spreadsheet edits."""
from test_api import client,login
from test_pnl import values
from test_pnl_reports import sources
from test_pnl_sheet import request


def test_allocation_only_edit_is_visible_in_batch_change_history(client):
    sources();login(client)
    report=client.get('/pnl-sheet?since=2026-09&until=2026-09').json()['months'][0]
    accounts={a['provider']:a['id'] for a in report['channels']['accounts']}
    initial={'month':report['month'],**values(report)}
    next(line for line in initial['lines'] if line['code']=='cogs')['allocation']={accounts['wb']:'200.00',accounts['ozon']:'100.01'}
    first=client.post('/pnl-sheet/save',json=request('actual',[initial]))
    assert first.status_code==200,first.text
    report=first.json()['months'][0]
    edited={'month':report['month'],**values(report)}
    next(line for line in edited['lines'] if line['code']=='cogs')['allocation']={accounts['wb']:'100.00',accounts['ozon']:'200.01'}
    second=client.post('/pnl-sheet/save',json=request('actual',[edited]))
    assert second.status_code==200,second.text
    assert second.json()['changed_cells']==1
    after=next(row for row in second.json()['months'][0]['channels']['rows'] if row['code']=='cogs')
    assert after['values']=={accounts['wb']:'100.00',accounts['ozon']:'200.01'}
    history=client.get('/pnl-sheet/history?since=2026-09&until=2026-09').json()['items']
    latest=next(item for item in history if item['request_key']==second.json()['request_key'])
    assert latest['changed_cells']==1
    change=next(item for item in latest['changes'] if item['code']=='cogs')
    assert change['before']!=change['after']
