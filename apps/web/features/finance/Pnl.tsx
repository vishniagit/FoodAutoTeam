'use client';
import {useEffect,useRef,useState,type FormEvent} from 'react';
import Link from 'next/link';
import {usePathname,useSearchParams} from 'next/navigation';
import {useQuery,useQueryClient} from '@tanstack/react-query';
import {CalendarDays} from 'lucide-react';
import type {ColumnDef} from '@tanstack/react-table';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Badge,Button,DateInput,EmptyState,EntityHeader,ErrorState,KpiRow,Skeleton} from '../../ui';
import {useNotice} from '../../ui/Toast';
import {DataTable} from '../../ui/DataTable';
import {SearchInput} from '../../ui/SearchInput';
import {PnlSettingsForm} from './PnlForm';
import {PnlReadiness,PnlReadinessSummary} from './PnlReadiness';
import {PnlTable,PnlTotalAmount,draftNote,revenueShare,totalChanged,totalKnown} from './PnlTable';
import {PnlExplain,pnlHref} from './PnlEvidence';
import {usePnlEditor} from './pnlEditor';
import {PnlChannels,PnlPeriodView,PnlPlan,monthDelta} from './PnlReports';
import {shiftMonth} from './PnlTools';
import {dayName,dayRange,type PnlReport,type PnlRow} from './pnl';
import styles from './Pnl.module.css';
import {PnlProductPlan} from './PnlProductPlan';
import {PnlChangeHistory} from './PnlLineCard';
const articles=(count:number)=>{const tail=count%10,teen=count%100>=11&&count%100<=14;return count+' '+(teen||tail===0||tail>=5?'статей':tail===1?'статья':'статьи')};
type View='report'|'period'|'auto'|'manual'|'plan'|'readiness';
const titles:Record<View,string>={report:'P&L',period:'Динамика',auto:'Источники',manual:'Заполнение',plan:'План',readiness:'Закрытие месяца'};
const monthNow=()=>{const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Moscow',year:'numeric',month:'2-digit'}).formatToParts(new Date());return parts.find(p=>p.type==='year')!.value+'-'+parts.find(p=>p.type==='month')!.value};
function MonthControl({month}:{month:string}){
 const path=usePathname(),[chosen,setChosen]=useState(month),ref=useRef<HTMLDetailsElement>(null);
 const valid=/^(20\d{2}|2100)-(0[1-9]|1[0-2])$/.test(chosen),label=/^(20\d{2}|2100)-(0[1-9]|1[0-2])$/.test(month)?new Intl.DateTimeFormat('ru-RU',{year:'numeric',month:'long',timeZone:'UTC'}).format(new Date(month+'-01T00:00:00Z')):month;
 return <details ref={ref} className={styles.month} onKeyDown={event=>{if(event.key==='Escape'){event.preventDefault();ref.current!.open=false;ref.current!.querySelector('summary')?.focus()}}}><summary className="fat-button fat-button-secondary" role="button" aria-label={'Месяц: '+label}><CalendarDays size={16} aria-hidden="true"/>{label}</summary><div className={styles.monthPanel}><DateInput label="Месяц P&L" type="month" min="2000-01" max="2100-12" value={chosen} onChange={event=>setChosen(event.target.value)} onKeyDown={event=>{if(event.key==='Enter')event.preventDefault()}}/>{valid&&<Link className="fat-button fat-button-primary" href={path+'?month='+chosen} onClick={()=>{ref.current!.open=false}}>Открыть месяц</Link>}</div></details>;
}
export function Pnl({view='report'}:{view?:View}){
 const params=useSearchParams(),client=useQueryClient(),month=params.get('month')??monthNow();
 const query=useQuery({queryKey:['pnl',month],queryFn:()=>api<PnlReport>('/pnl/'+encodeURIComponent(month)),refetchOnWindowFocus:false,enabled:view!=='period'});
 const header=<EntityHeader title={titles[view]} description="Управленческий отчёт по начислению" period={<MonthControl key={month} month={month}/>}/>;
 if(view==='period')return <div className={styles.workspace}>{header}<PnlPeriodView key={month} month={month}/></div>;
 if(query.isPending)return <>{header}<Skeleton/></>;const status=(query.error as {status?:number}|null)?.status;if(!query.data||status===401||status===403)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 return <PnlWorkspace key={month+':'+view} data={query.data} view={view} saved={value=>client.setQueryData(['pnl',month],value)} refresh={()=>void query.refetch()} refreshing={query.isFetching} loadError={query.error}/>;
}
function PnlWorkspace({data,view,saved,refresh,refreshing,loadError}:{data:PnlReport;view:View;saved:(data:PnlReport)=>void;refresh:()=>void;refreshing:boolean;loadError:Error|null}){
 const [notice,inline]=useNotice(),editor=usePnlEditor(data,value=>{saved(value);notice('Сохранено. Итоги пересчитаны.')}),[editing,setEditing]=useState(view==='manual'),[reveal,setReveal]=useState<string>(),[settingsOpen,setSettingsOpen]=useState(()=>typeof window!=='undefined'&&window.location.hash==='#pnl-settings');
 const previous=useQuery({queryKey:['pnl',shiftMonth(data.month,-1)],queryFn:()=>api<PnlReport>('/pnl/'+shiftMonth(data.month,-1)),enabled:view==='report',refetchOnWindowFocus:false,retry:false});
 const tableView=view==='report'||view==='manual',empty=data.rows.every(row=>row.amount===null)&&!data.rows.some(row=>row.manual.mode!=='auto');
 const viewportRoot=useRef<HTMLDivElement>(null);
 useEffect(()=>{
  const viewport=window.visualViewport;
  const fit=()=>{const root=viewportRoot.current;if(!root)return;const height=viewport?.height??window.innerHeight;const inset=viewport&&viewport.scale===1?Math.max(0,window.innerHeight-height-viewport.offsetTop):0;root.style.setProperty('--pnl-visible-height',height+'px');root.style.setProperty('--pnl-keyboard-inset',inset+'px')};
  fit();viewport?.addEventListener('resize',fit);viewport?.addEventListener('scroll',fit);window.addEventListener('resize',fit);return()=>{viewport?.removeEventListener('resize',fit);viewport?.removeEventListener('scroll',fit);window.removeEventListener('resize',fit)};
 },[]);
 const canEdit=tableView&&!editor.readonly;
 const submit=async(event:FormEvent<HTMLFormElement>)=>{event.preventDefault();const code=await editor.submit();if(code==='settings'){setSettingsOpen(true);requestAnimationFrame(()=>document.getElementById('pnl-settings')?.scrollIntoView?.({block:'center'}))}else if(code)setReveal(code)};
 const start=()=>{setEditing(true);setReveal(undefined)};
 const cancel=()=>{if(editor.reset()&&view==='report')setEditing(false)};
 const revenue=editor.preview.totals.find(total=>total.key==='net_revenue');
 const kpis=['net_revenue','gross_profit','contribution','net_profit'].flatMap(key=>{const total=editor.preview.totals.find(total=>total.key===key);if(!total)return [];const share=key==='net_revenue'?'':revenueShare(total,revenue);const before=previous.data?.totals.find(item=>item.key===key),now=totalKnown(total),then=before?totalKnown(before):null,delta=monthDelta(now,then);
  return [{label:total.label,value:<PnlExplain data={editor.preview} total={total} stale={totalChanged(total,editor)}><PnlTotalAmount total={total} approx={false}/></PnlExplain>,
   ...(delta?{delta,deltaTone:Number(now)>Number(then)?'success' as const:Number(now)<Number(then)?'danger' as const:'neutral' as const}:{}),
   note:totalChanged(total,editor)?'Черновик · не сохранено':[total.complete?'Расчёт полный':draftNote(total),share].filter(Boolean).join(' · ')}]});
 return <div ref={viewportRoot} className={styles.workspace}><EntityHeader title={titles[view]} description="Управленческий отчёт по начислению" period={<MonthControl month={data.month}/>} primary={canEdit&&!editing&&!empty?<Button type="button" onClick={start}>Редактировать</Button>:undefined} menu={<><Button type="button" variant="ghost" size="small" disabled={refreshing||editor.save.isPending} onClick={refresh}>Обновить данные</Button><Link className="fat-link" onClick={()=>{if(view==='manual')setSettingsOpen(true)}} href={'/finance/pnl/manual?month='+data.month+'#pnl-settings'}>Параметры учёта</Link><a className="fat-link" href={'/api/pnl/'+data.month+'/export.xlsx'} download>Скачать Excel</a><a className="fat-link" href={'/api/pnl/'+data.month+'/export.pdf'} download>Скачать PDF</a></>}/>
 <div className={styles.metadata}><Badge tone={data.status==='closed'?'success':'info'}>{data.status==='closed'?'Месяц закрыт':'Черновик'}</Badge><span>{dayRange(data.since,data.until)}</span><span>Версия {data.version} · данные на {dayName(data.as_of)}</span>{refreshing&&<span role="status">Обновление…</span>}</div>
 {loadError&&<ErrorState error={loadError} retry={refresh}/>}
 <PnlReadinessSummary data={data} dirty={editor.dirty}/>
 {view==='report'&&!empty&&<KpiRow items={kpis}/>}
 {(!empty||editing||!tableView)&&<PnlProgress data={data} dirty={editor.dirty}/>}
 {editor.readonly&&tableView&&<p className={styles.notice}>{data.status==='closed'?'Месяц закрыт. Просмотр источников доступен; изменения — через корректировку.':editor.uncertain?'Запись приостановлена до сверки результата последнего сохранения.':'Этот отчёт доступен вам для просмотра.'}</p>}
 {tableView?empty&&!editing?<EmptyState title="Данных за месяц пока нет" description="Начните с отчётов площадок или внесите подтверждённые суммы вручную. Отсутствующие данные будут отмечены отдельно." action={<>{!editor.readonly&&<Button type="button" onClick={start}>Заполнить вручную</Button>}<Link className="fat-button fat-button-secondary" href={'/finance/pnl/auto?month='+data.month}>Проверить источники</Link></>}/>:<form id="pnl-month-form" noValidate onSubmit={event=>void submit(event)} className={styles.form} aria-busy={editor.save.isPending}>
  {editing&&<details id="pnl-settings" className={styles.panel} open={settingsOpen} onToggle={event=>setSettingsOpen(event.currentTarget.open)}><summary>Параметры учёта <span className={styles.muted}>{editor.form.settings.tax_regime?'· '+editor.form.settings.tax_regime:'· нужно подтвердить'}</span>{editor.settingsChanged&&<Badge tone="info">Не сохранено</Badge>}</summary><PnlSettingsForm editor={editor}/>{editor.settingsError&&<p role="alert" className={styles.fieldError}>{editor.settingsError}</p>}</details>}
  <PnlTable data={data} editor={editor} editing={editing} view={view==='manual'?'manual':'report'} revealCode={reveal} refresh={refresh}/>
 </form>:view==='auto'?<PnlSources data={data}/>:view==='plan'?<><PnlPlan key={data.month} data={data} saved={saved}/><details className={styles.panel}><summary>Товарный сценарий и прогноз вклада</summary><PnlProductPlan month={data.month}/></details></>:<PnlReadiness data={data} saved={saved}/>}
 {view==='report'&&!editing&&<PnlChannels data={data}/>}
 {editor.stale&&editor.dirty&&<section className={styles.notice} role="status"><p>На сервере изменились данные. Ваш ввод сохранён в таблице.</p><div className={styles.rowActions}>{editor.canAcceptSources&&<Button type="button" variant="secondary" onClick={editor.acceptSources}>Принять обновлённые источники</Button>}<Button type="button" variant="secondary" onClick={()=>editor.reload()}>Перечитать актуальную форму</Button><Button type="button" variant="ghost" onClick={refresh}>Обновить данные</Button></div></section>}
 {tableView&&<PnlChangeHistory data={data}/>}
 {editor.save.error&&<ErrorState error={editor.save.error}/>}{editor.uncertain&&<div className={styles.notice} role="status"><p>Результат сохранения неизвестен. Ваш черновик сохранён в форме. Обновите данные и перечитайте форму перед новой записью.</p><Button type="button" variant="secondary" onClick={refresh}>Обновить данные</Button><Button type="button" variant="secondary" onClick={()=>editor.reload()}>Перечитать актуальную форму</Button></div>}{inline}
 {editing&&canEdit&&(editor.dirty||view==='report'||editor.save.isPending)&&<div className={styles.saveBar} role="region" aria-label="Сохранение P&L"><div><strong>{editor.dirty?'Есть несохранённые изменения':'Изменений нет'}</strong><small>{articles(editor.changedCodes.size)}{editor.settingsChanged?' · параметры учёта':''} · итоги черновика пересчитаны, на сервере — после сохранения</small></div><Button type="button" variant="secondary" disabled={editor.save.isPending} onClick={cancel}>{editor.dirty?'Отменить изменения':'Завершить редактирование'}</Button><Button type="submit" form="pnl-month-form" disabled={!editor.dirty||editor.stale||editor.save.isPending||editor.uncertain}>{editor.save.isPending?'Сохранение…':'Сохранить и пересчитать'}</Button></div>}
 </div>;
}
function PnlProgress({data,dirty}:{data:PnlReport;dirty:boolean}){
 const missing=data.rows.filter(row=>!row.complete),empty=missing.filter(row=>row.amount===null).length;
 return <section className={styles.progress} aria-label="Недостающие данные P&L"><details><summary><span>{dirty?'По данным сервера: ':'Полный расчёт: '}<strong>{data.rows.length-missing.length} / {data.rows.length}</strong></span><Badge tone={missing.length?'warning':'success'}>{missing.length?'Требуют внимания: '+missing.length:'Все суммы рассчитаны'}</Badge></summary>{missing.length>0?<><p className={styles.muted}>Нет суммы: {empty}. Неполные или непроверенные: {missing.length-empty}. Автозаполнение не означает ручной проверки.</p><ul>{missing.map(row=><li key={row.code}><div><strong>{row.label}</strong><p>{row.issues?.[0]?.title??row.auto.issues?.[0]?.title??row.auto.source}</p></div><Link className="fat-link" href={pnlHref('/finance/pnl/manual',data,row.code)}>Заполнить</Link></li>)}</ul></>:<p className={styles.muted}>Расчёт заполнен. Ручная проверка, внешняя сверка и закрытие показаны отдельно выше.</p>}</details></section>;
}
const manualCodes=new Set(['other_income','writeoffs','depreciation','taxes','vat_adjustment']);
const isManual=(row:PnlRow)=>!!row.custom||manualCodes.has(row.code)&&row.auto.amount===null;
function sourceColumns(data:PnlReport):ColumnDef<PnlRow>[]{
 return [
  {id:'label',header:'Статья',cell:({row:{original:row}})=>row.label},
  {id:'source',header:'Источник',cell:({row:{original:row}})=>{const manual=isManual(row);return <><span>{manual?'Ручной документ':row.auto.source}</span><small><Link className="fat-link" href={pnlHref(row.auto.href,data,row.code)}>{manual?'Открыть статью':'Проверить источник'}</Link></small></>}},
  {id:'auto',header:'Из системы',meta:{className:styles.number},cell:({row:{original:row}})=><PnlExplain data={data} row={row}>{row.auto.amount===null?'—':helpMoney(row.auto.amount)}</PnlExplain>},
  {id:'state',header:'Состояние',cell:({row:{original:row}})=>{const manual=isManual(row);return <><Badge tone={manual?row.complete?'success':'neutral':row.auto.complete?'success':row.auto.amount===null?'danger':'warning'}>{manual?row.complete?'Внесено вручную':'Заполнить вручную':row.auto.complete?'Источник полный':row.auto.amount===null?'Нет данных':'Неполные данные'}</Badge>{row.manual.mode!=='auto'&&!manual&&<small>В P&L есть ручная сумма</small>}</>}},
 ];
}
function PnlSources({data}:{data:PnlReport}){
 const [search,setSearch]=useState('');const rows=data.rows.filter(row=>(row.label+' '+row.auto.source).toLocaleLowerCase('ru').includes(search.toLocaleLowerCase('ru')));
 return <><section className={styles.tablePanel}><div className={styles.tableTools}><div><h2>Источники сумм</h2><span className={styles.muted}>{rows.length} из {data.rows.length} статей · чтение сохранённых данных</span></div><SearchInput label="Поиск источника P&L" value={search} onValueChange={setSearch} placeholder="Найти источник"/></div>{!rows.length?<EmptyState title="Источники не найдены" description="Попробуйте другой запрос." action={<Button type="button" variant="secondary" onClick={()=>setSearch('')}>Сбросить поиск</Button>}/>:<DataTable data={rows} columns={sourceColumns(data)} label="Источники P&L" sortable={false} stickyHeader={false} rowHeader="label" className={styles.sourcesTable} frameClassName={styles.tableViewport} rowId={row=>row.code}/>}</section><details className={styles.panel}><summary>Полнота загрузок и основание себестоимости</summary><p>{data.cost_method}. Упаковку, фулфилмент и доставку не следует включать повторно.</p><ul className={styles.checklist}>{data.quality.map(source=><li key={source.key}><span>{source.label}<small>{source.description}</small></span><Badge tone={source.state==='current_partial'?'info':source.complete?'success':'warning'}>{source.state==='current_partial'?'Текущий месяц':source.complete?'Полнота по правилам':'Проверить'}</Badge><Link className="fat-link" href={pnlHref(source.href,data)}>Открыть</Link></li>)}</ul></details>{data.bank_tax_payments!==null&&<p className={styles.notice}>Налоговые платежи в журнале: {helpMoney(data.bank_tax_payments)}. Начисленный налог месяца подтверждается отдельно.</p>}</>;
}
