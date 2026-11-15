from pathlib import Path
import json,shutil,re,hashlib,collections
import sys
src=Path(sys.argv[1]);dst=Path('apps/platform/src/lab/fixtures/real');dst.mkdir(parents=True,exist_ok=True)
shutil.copyfile(src/'real-snapshot-20261114.json',dst/'snapshot.json');shutil.copytree(src/'photos',dst/'photos',dirs_exist_ok=True)
r=json.loads((dst/'snapshot.json').read_text());photos=json.loads((dst/'photos/index.json').read_text())
def num(v):return float(v) if v is not None else None
def pct(now,prev):return (now/prev-1)*100 if now is not None and prev not in [None,0] else None
canonical={}
for section in ['finance_last60','finance_2026_10','sales_last30','stock']:
 for item in r[section]['products']:
  if item.get('id') and item.get('code'): canonical.setdefault(item['code'],item['id'])
sources={}
for source in ['finance_last60','finance_2026_10','sales_last30','stock']:
 for p in r[source]['products']:
  if p.get('shared') or (not p.get('id') and not p.get('code')): continue # unallocated provider expenses, not products
  key=canonical.get(p.get('code')) or p.get('id') or p['code'];sources.setdefault(key,{}).setdefault(source,[]).append(p)
trends={p['id']:p for p in r['trends']['items']}
products=[]
for id,blocks in sources.items():
 p=next(iter(blocks.get('sales_last30',blocks.get('finance_2026_10',blocks.get('finance_last60',blocks.get('stock'))))))
 salesRows=blocks.get('sales_last30',[])
 sales=dict(salesRows[0]) if salesRows else {}
 if salesRows:
  for metric in ['revenue','previous_revenue','units','returns']:
   values=[num(row.get(metric)) for row in salesRows];sales[metric]=sum(values) if all(v is not None for v in values) else None
  channels={}
  for row in salesRows:
   for provider,values in row.get('channels',{}).items():
    channel=channels.setdefault(provider,{'revenue':0,'units':0});channel['revenue']+=num(values['revenue']);channel['units']+=values['units']
  sales['channels']=channels
 fin=blocks.get('finance_2026_10',[{}])[0];stocks=blocks.get('stock',[]);trend=trends.get(id,{})
 code=p.get('code') or '';revenue=num(sales.get('revenue'));previous=num(sales.get('previous_revenue'));units=sales.get('units')
 stock=sum(s['available'] for s in stocks) if stocks and all(s.get('quantity_complete') for s in stocks) else None
 tasks=[t for t in r['tasks']['items'] if t.get('product',{} ) and t['product'].get('id')==id]
 contentTasks=[t for t in tasks if re.search('карточ|фото|контент|атрибут|описан',t['title'],re.I)]
 status='Нет остатка' if stock==0 else 'На сверке' if stock is None else 'Требует проверки' if tasks or fin.get('cost') is None else 'В наличии'
 tone='danger' if stock==0 else 'warning' if stock is None or tasks or fin.get('cost') is None else 'success'
 channels={k:{'revenue':num(v['revenue']),'units':v['units']} for k,v in sales.get('channels',{}).items()}
 products.append(dict(id=id,code=code,name=p['name'],photo=code+'.webp' if code in photos else None,category='Продукты питания',weight=None,price=round(revenue/units,2) if revenue is not None and units else None,cost=num(fin.get('cost')),stock=stock,status=status,tone=tone,marketplaces=list(channels) or sorted(set(s['provider'] for s in stocks)) or fin.get('providers',[]),quality=None,revenue=revenue,previous=previous,change=pct(revenue,previous),units=units,returns=sales.get('returns'),channels=channels,trend=trend.get('units',[]),trendLabels=r['trends']['weeks'] if trend.get('units') else [],trendStatus=trend.get('status'),profit=num(fin.get('profit')),margin=num(fin.get('margin')),cogs=num(fin.get('cogs')),fees=num(fin.get('fees')),payout=num(fin.get('payout')),contentTasks=[t['id'] for t in contentTasks],taskIds=[t['id'] for t in tasks],stockSources=[{'provider':s['provider'],'available':s['available'],'complete':s.get('quantity_complete'),'status':s['status']} for s in stocks]))
products.sort(key=lambda p:p['revenue'] if p['revenue'] is not None else -1,reverse=True)
tasks=[]
for t in r['tasks']['items']:
 status={'open':'Запланировано','in_progress':'В работе','review':'Проверка','done':'Готово'}.get(t['status'],t['status_name'])
 owner=t['assignee_name'] or t['role_name'];initials=''.join(w[0] for w in owner.split()[:2]).upper()
 tasks.append(dict(id=t['id'],title=t['title'],owner=owner,initials=initials,status=status,priority='Высокий' if t['priority']=='high' else 'Обычный',due=t['due_at'][:10] if t['due_at'] else None,group=t['source_name'],role=t['role'],bucket=t['bucket'],overdueDays=t['overdue_days'],productId=t['product']['id'] if t.get('product') else None,source=t['source'],rawStatus=t['status']))
def pnl(name):
 section=r[name]
 blockers={x['key']:x['title'] for x in section.get('blockers',[])}
 return {
  'rows':[{'id':x['code'],'label':x['label'],'group':x['group'],'sign':x['sign'],'amount':num(x['amount']),'status':x['status'],'issues':[i['title'] for i in x['issues']],'blockers':[blockers[x['code']]] if x['code'] in blockers else [],'source':x.get('auto',{}).get('source'),'complete':x['complete']} for x in section['rows']],
  'totals':[{'key':x['key'],'label':x['label'],'amount':num(x['amount']),'draft':num(x['draft_amount']),'complete':x['complete'],'formula':x['formula'],'knownCount':x['known_count'],'rowCodes':x['row_codes']} for x in section['totals']]
 }
sales=r['sales_last30'];finance=r['finance_last60'];oct=r['finance_2026_10'];
model={'provenance':{'kind':'snapshot','generated':r['generated'],'tenant':'demo','sourceSha256':hashlib.sha256((dst/'snapshot.json').read_bytes()).hexdigest(),'note':r['note']},'products':products,'tasks':tasks,'pnl':{'oct':pnl('pnl_2026_10'),'sep':pnl('pnl_2026_09')},'sales':{'since':sales['since'],'until':sales['until'],'previous':sales['previous'],'total':sales['total'],'unitsBasis':sales['units_basis'],'revenueBasis':sales['revenue_basis'],'providers':sales['providers'],'daily':sales['daily']},'finance':{'since':finance['since'],'until':finance['until'],'total':finance['total'],'providers':finance['providers'],'daily':finance['daily'],'gaps':[{k:v for k,v in x.items() if k!='href'} for x in finance['gaps']]},'october':{'daily':oct['daily'],'total':oct['total'],'providers':oct['providers']},'trends':{'timeline':r['trends']['timeline'],'weeks':r['trends']['weeks']},'trend':[sum(float(d.get(k,0)) for k in ['wb','ozon','ym'])/1000 for d in sales['daily']]}
# Only a presentation whitelist enters the web bundle. No account IDs, remote URLs,
# source proofs, internal links, tokens, credentials or cookies.
for section in ['sales','finance','october']:
 for p in model[section]['providers']:
  for key in ['account_id','lines','unknown']:p.pop(key,None)
(dst/'model.json').write_text(json.dumps(model,ensure_ascii=False,separators=(',',':')))
print('products',len(products),'photos',len(photos),'tasks',len(tasks),'model bytes',(dst/'model.json').stat().st_size)
