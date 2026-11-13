// All finance responses and writes are synthetic. Authentication uses the local acceptance fixture.
export const sheetMonths=['2026-08','2026-09','2026-10'];
const proof='a'.repeat(64),forecastProof='f'.repeat(64);
const cents=value=>{const text=String(value),negative=text.startsWith('-'),[whole,fraction='']=text.replace(/^[+-]/,'').split('.');return(BigInt(whole)*100n+BigInt(fraction.padEnd(2,'0')))*(negative?-1n:1n)};
const decimal=value=>{const negative=value<0n,n=negative?-value:value;return(negative?'-':'')+n/100n+'.'+String(n%100n).padStart(2,'0')};
const manual=(amount=null)=>({mode:amount===null?'auto':'replace',amount,source_note:amount===null?'':'Синтетический акт руководителя',verified:amount!==null,source_proof:amount===null?null:proof});
const row=(code,label,sign,amount,group)=>({code,label,group,sign,amount,complete:amount!==null,auto:{amount,complete:amount!==null,source:'Синтетический источник',href:'/finance/expenses',basis_hash:proof},manual:manual(),source_proof:proof});
export function sheetReport(month,{readonly=false}={}){
 const closed=month==='2026-08',company={...row('company_opex','Расходы компании',-1,'400.00','company'),amount:'450.00',manual:manual('450.00')};
 const rows=[row('sales','Выручка от продаж',1,'1000.00','revenue'),row('cogs','Себестоимость проданного товара',-1,'200.00','goods'),company,
  {...row('custom:office-detail','В том числе офис',-1,'100.00','company'),parent_code:'company_opex',contributing:false,
   custom:{article_id:'office-detail',catalog_version:1,name:'В том числе офис',parent_code:'company_opex',group:'company',sign:-1,effect:'detail',amount:'100.00',source_note:'Уже включено в общую сумму',verified:true,source_proof:proof},manual:manual('100.00')},
  row('taxes','Налоги',-1,null,'tax')];
 const result={id:'synthetic-'+month,month,since:month+'-01',until:month+'-'+(month==='2026-09'?'30':'31'),as_of:'2026-11-13',version:2,status:closed?'closed':'draft',source_hash:proof,
  can_write:!readonly&&!closed,can_transition:!readonly,can_close:false,history_count:0,payroll_access:false,bank_tax_payments:null,cost_method:'Синтетические версии на дату',quality:[],blockers:[],attachments:[],
  settings:{recognition_basis:'accrual',tax_regime:'Учебная система',vat_status:'not_payer',tax_rate:null,vat_rate:null,tax_effective_from:null,business_expenses_confirmed:false,delivery_treatment:'journal_opex',self_buyouts:'as_source',accounting_note:''},
  rows,totals:[],layout:[{kind:'row',code:'sales'},{kind:'row',code:'cogs'},{kind:'total',code:'gross_profit'},{kind:'row',code:'company_opex'},{kind:'row',code:'taxes'},{kind:'total',code:'net_profit'}],
  budget:{version:3,lines:{sales:'1200.00',cogs:'250.00',company_opex:'500.00'},approved:{version:1,lines:{sales:'1100.00',cogs:'220.00',company_opex:'400.00'},approved_at:'2026-08-01T09:00:00Z',reason:'Синтетический базовый план'}},
  forecast:{version:1,lines:{sales:'1300.00'},effective_lines:{sales:'1300.00',cogs:'200.00',company_opex:'450.00'},automatic_lines:{sales:'1000.00',cogs:'200.00',company_opex:'450.00'},commitments:{},history_count:1,current_source_proof:forecastProof,source_proof:forecastProof,stale:false}};
 return recalculate(result);
}
function recalculate(report){
 for(const r of report.rows){
  if(r.custom){r.amount=r.custom.amount;r.complete=r.custom.verified;continue}
  const automatic=r.auto.amount===null?null:cents(r.auto.amount),entered=r.manual.amount===null?null:cents(r.manual.amount);
  r.amount=r.manual.mode==='auto'?r.auto.amount:r.manual.mode==='replace'?r.manual.amount:automatic===null||entered===null?null:decimal(automatic+entered);
  r.complete=r.amount!==null&&(r.manual.mode==='auto'?r.auto.complete:r.manual.verified);
 }
 const total=(key,label,codes)=>{const rows=report.rows.filter(r=>r.contributing!==false&&(codes.includes(r.code)||r.parent_code&&codes.includes(r.parent_code))),known=rows.filter(r=>r.amount!==null),amount=decimal(known.reduce((n,r)=>n+cents(r.amount)*BigInt(r.sign),0n)),complete=rows.every(r=>r.complete);return{key,label,row_codes:rows.map(row=>row.code),amount:complete?amount:null,draft_amount:amount,known_count:known.length,complete,formula:'Синтетическая формула'}};
 report.totals=[total('net_revenue','Выручка за вычетом возвратов',['sales']),total('gross_profit','Валовая прибыль',['sales','cogs']),total('contribution','Прибыль после расходов',['sales','cogs','company_opex']),total('net_profit','Чистая прибыль',['sales','cogs','company_opex','taxes'])];
 return report;
}
export function sheetBreakdown(month,code='company_opex',report=sheetReport(month)){
 const frozen=month==='2026-08',row=report.rows.find(row=>row.code===code)??report.rows[2];return{month,code,label:row.label,amount:row.amount,automatic_amount:row.auto.amount,manual_amount:row.manual.amount,manual_mode:row.manual.mode,complete:row.complete,
  source_hash:proof,version:report.version,frozen,detail_available:!frozen,notice:frozen?'Зафиксированный итог. Историческая детализация недоступна.':'Расшифровка автоматического основания; ручной итог показан отдельно.',
  categories:frozen?[]:[{code:'rent',label:'Аренда',amount:'100.00',count:1,displayed_amount:'100.00',has_more:false,items:[{id:'cash:synthetic-rent-'+month,type:'cash',label:'Учебная аренда офиса',amount:'100.00',paid_on:'2026-11-02',period:month,href:'/finance/expenses?operation=synthetic-rent-'+month,source_note:'Синтетический акт аренды'}]},
   {code:'protected',label:'Команда и офис — без персональной детализации',amount:'300.00',count:null,displayed_amount:'300.00',has_more:false,items:[]}],
  custom_children:[{code:'custom:office-detail',label:'В том числе офис',amount:'100.00',effect:'detail',included_in_parent:true}],
  reconciliation:{basis:'automatic',known_amount:frozen?null:'400.00',remainder:frozen?null:'0.00',complete:!frozen}};
}
export async function installSheetHarness(page,{readonly=false,rejectSave=false,uncertainSave=false}={}){
 const state={reports:Object.fromEntries(sheetMonths.map(month=>[month,sheetReport(month,{readonly})])),saves:[],unexpected:[],breakdowns:[],changes:[],history:[],receipts:new Map(),catalog:[{id:'office-detail',name:'В том числе офис',parent_code:'company_opex',version:1,active:true},{id:'travel-cost',name:'Расходы на командировки',parent_code:'company_opex',version:1,active:true}]};
 await page.route('**/api/pnl-sheet**',async route=>{
  const request=route.request(),url=new URL(request.url());
  if(request.method()==='GET'&&url.pathname.endsWith('/history'))return route.fulfill({json:{items:state.history}});
  if(request.method()==='GET')return route.fulfill({json:{since:'2026-08',until:'2026-10',months:sheetMonths.map(month=>state.reports[month])}});
  if(request.method()==='POST'&&url.pathname.endsWith('/save')){
   const body=request.postDataJSON();state.saves.push(body);
   if(rejectSave)return route.fulfill({status:409,json:{detail:'Версия сентября изменилась. Ваш ввод сохранён.'}});
   const prior=state.receipts.get(body.request_key);
   if(prior)return route.fulfill({json:{...prior,replayed:true,months:prior.months.map(report=>state.reports[report.month])}});
   for(const edit of body.months){
    const current=state.reports[edit.month];
    if(!current||current.status==='closed'||readonly){state.unexpected.push({month:edit.month,action:'protected write'});return route.fulfill({status:409,json:{detail:'Защищённый месяц'}})}
   }
   const changes=[];
   for(const edit of body.months){
    const current=state.reports[edit.month],before=structuredClone(current);
    if(body.mode==='actual'){
     for(const change of edit.lines??[]){const row=current.rows.find(row=>row.code===change.code);if(row)row.manual={...row.manual,...change}}
     if(edit.custom_articles){
      const wanted=new Set(edit.custom_articles.map(custom=>custom.article_id));current.rows=current.rows.filter(row=>!row.custom||wanted.has(row.custom.article_id));
      for(const change of edit.custom_articles){
       const definition=state.catalog.find(article=>article.id===change.article_id),parent=current.rows.find(row=>row.code===definition?.parent_code);if(!parent)continue;
       let target=current.rows.find(row=>row.custom?.article_id===change.article_id);
       if(!target){target={...row('custom:'+definition.id,definition.name,parent.sign,null,parent.group),parent_code:parent.code};current.rows.push(target)}
       target.custom={name:definition.name,parent_code:parent.code,group:parent.group,sign:parent.sign,...change};target.contributing=change.effect==='additional';target.manual={mode:'replace',amount:change.amount,source_note:change.source_note,verified:change.verified,source_proof:change.source_proof};
      }
     }
     current.version+=1;recalculate(current);
    }else if(body.mode==='budget'){current.budget.version+=1;current.budget.lines=Object.fromEntries((edit.lines??[]).map(row=>[row.code,row.amount]))}
    else if(body.mode==='forecast'){current.forecast.version+=1;current.forecast.lines=Object.fromEntries((edit.lines??[]).map(row=>[row.code,row.amount]))}
    const monthly=current.rows.filter(row=>body.mode==='actual'?row.manual.amount!==before.rows.find(prior=>prior.code===row.code)?.manual.amount:current[body.mode].lines[row.code]!==before[body.mode].lines[row.code]).map(row=>{
     const prior=before.rows.find(prior=>prior.code===row.code);return{month:edit.month,code:row.code,label:row.label,
      before:body.mode==='actual'?prior?.manual??null:{amount:before[body.mode].lines[row.code]??null},after:body.mode==='actual'?row.manual:{amount:current[body.mode].lines[row.code]??null},
      before_amount:body.mode==='actual'?prior?.amount??null:before[body.mode].lines[row.code]??null,after_amount:body.mode==='actual'?row.amount:current[body.mode].lines[row.code]??null};
    });changes.push(...monthly);
    state.changes.push({id:'change-'+edit.month,version:current.version,created_at:'2026-11-13T10:00:00Z',actor:'local:synthetic-manager',changes:monthly});
   }
   state.history.push({id:'batch-'+body.request_key,request_key:body.request_key,actor:'Тестовый руководитель',created_at:'2026-11-13T10:00:00Z',reason:body.reason,mode:body.mode,
    months:body.months.map(edit=>({month:edit.month,mode:body.mode,version:body.mode==='actual'?state.reports[edit.month].version:state.reports[edit.month][body.mode].version,changed_cells:changes.filter(change=>change.month===edit.month).length})),changed_cells:changes.length,changes});
   const result={request_key:body.request_key,mode:body.mode,months:body.months.map(edit=>state.reports[edit.month]),changed_cells:changes.length,actor:'Тестовый руководитель',created_at:'2026-11-13T10:00:00Z'};
   state.receipts.set(body.request_key,structuredClone(result));
   if(uncertainSave)return route.fulfill({status:503,json:{detail:'Сервер сохранил данные, но подтверждение не получено'}});
   return route.fulfill({json:result});
  }
  state.unexpected.push({method:request.method(),path:url.pathname});return route.fulfill({status:500,json:{detail:'Unexpected synthetic sheet write'}});
 });
 await page.route('**/api/pnl/**',async route=>{
  const request=route.request(),url=new URL(request.url()),parts=url.pathname.split('/'),month=parts[3];
  if(request.method()==='GET'&&url.pathname.endsWith('/articles'))return route.fulfill({json:{items:state.catalog,parents:[{code:'company_opex',label:'Расходы компании',group:'company',sign:-1}]}});
  if(request.method()==='GET'&&url.pathname.endsWith('/breakdown')){
   const code=url.searchParams.get('code')??'company_opex';state.breakdowns.push({month,code});return route.fulfill({json:sheetBreakdown(month,code,state.reports[month])})
  }
  if(request.method()==='GET'&&url.pathname.endsWith('/changes'))return route.fulfill({json:{items:state.changes.filter(row=>row.id.endsWith(month))}});
  if(request.method()==='GET'&&state.reports[month])return route.fulfill({json:state.reports[month]});
  if(request.method()==='GET')return route.fulfill({json:{items:[],parents:[],months:[],rows:[],stages:[],total:{rows:{},totals:{}}}});
  state.unexpected.push({method:request.method(),path:url.pathname});return route.fulfill({status:500,json:{detail:'Unexpected synthetic monthly write'}});
 });
 return state;
}
