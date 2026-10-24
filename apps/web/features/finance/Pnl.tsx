'use client';
import {useState} from 'react';
import Link from 'next/link';
import {useRouter,usePathname,useSearchParams} from 'next/navigation';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {helpMoney} from '../../lib/contextHelp';
import {Badge,Button,EntityHeader,ErrorState,Skeleton} from '../../ui';
import {GuardedDialog,GuardedForm} from '../../ui/FormGuard';
import {KpiRow} from '../../ui/KpiRow';
import {PnlForm} from './PnlForm';
import {PnlExplain,PnlMissing,PnlState,PnlIssues,TotalEvidence,pnlState,pnlHref} from './PnlEvidence';
import type {PnlReport,PnlTotal} from './pnl';
import styles from './Pnl.module.css';
type View='report'|'auto'|'manual'|'readiness';
const titles:Record<View,string>={report:'P&L',auto:'Из системы',manual:'Ручное заполнение',readiness:'Полнота'};
const monthNow=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Moscow',year:'numeric',month:'2-digit'}).format(new Date());

export function Pnl({view='report'}:{view?:View}){
 const params=useSearchParams(),router=useRouter(),path=usePathname(),client=useQueryClient();
 const month=params.get('month')??monthNow();
 const query=useQuery({queryKey:['pnl',month],queryFn:()=>api<PnlReport>('/pnl/'+encodeURIComponent(month)),refetchOnWindowFocus:false});
 const header=<EntityHeader title={titles[view]} description="Месячный P&L по начислению: данные системы и отдельный ручной ввод" action={<label className={styles.month}>Месяц P&L<input type="month" min="2000-01" max="2100-12" value={month} onChange={e=>{if(e.target.value)router.push(path+'?month='+e.target.value)}}/></label>}/>;
 if(query.isPending)return <>{header}<Skeleton/></>;if(query.error||!query.data)return <>{header}<ErrorState error={query.error} retry={()=>void query.refetch()}/></>;
 const data=query.data;
 const saved=(value:PnlReport)=>client.setQueryData(['pnl',month],value);
 return <div className={styles.workspace}>{header}<div className={styles.toolbar}><Badge tone={data.status==='closed'?'success':'warning'}>{data.status==='closed'?'Месяц закрыт':'Черновик'}</Badge><span>{data.since} — {data.until} · данные на {data.as_of}</span><Button variant="ghost" onClick={()=>void query.refetch()}>Обновить данные</Button></div>
 <p className="fat-notice">Автозаполнение читает уже сохранённые данные. Ручные суммы относятся к этому P&L и не меняют исходные отчёты, себестоимость или журнал. Поступления площадок, закупочные платежи и тело кредитов повторно в доходы и расходы не включаются.</p>
 {view!=='report'&&<PnlMissing data={data}/>}
 {view==='manual'?<PnlForm key={month} data={data} saved={saved} refresh={()=>void query.refetch()}/>:view==='auto'?<Automatic data={data}/>:view==='readiness'?<Readiness data={data} saved={saved}/>:<Report data={data}/>}
 </div>;
}

function Report({data}:{data:PnlReport}){
 const keys=['net_revenue','gross_profit','contribution','net_profit'];
 return <><KpiRow items={keys.map(key=>{const row=data.totals.find(t=>t.key===key)!;return {label:row.label,value:<PnlExplain data={data} total={row}>{row.amount===null?'Нужны данные':helpMoney(row.amount)}</PnlExplain>,note:row.complete?'По заполненным строкам P&L':'Есть неподтверждённые строки'}})}/>
 <PnlMissing data={data}/><section className="fat-panel"><h2>Отчёт за месяц</h2><p className="fat-muted">Расходы и возвраты вводятся положительными суммами; направление показано в таблице. Отрицательные суммы означают корректировку. Неизвестные суммы остаются пустыми. Нажмите сумму в колонке «В P&L» или «Нет данных», чтобы открыть выкладку.</p><div className="fat-table-wrap"><table className="fat-table"><thead><tr><th>Статья</th><th>Из системы</th><th>Ручная сумма</th><th>В P&L</th><th>Полнота</th></tr></thead><tbody>{data.rows.map(row=><tr key={row.code} id={'pnl-report-'+row.code} data-state={pnlState(row)}><th>{row.sign<0?'− ':'+ '}{row.label}</th><td>{row.auto.amount===null?'—':helpMoney(row.auto.amount)}</td><td>{row.manual.amount===null?'—':helpMoney(row.manual.amount)}<small className="fat-row-note">{row.manual.mode==='replace'?'Итог вручную':row.manual.mode==='add'?'Дополнение':'Из системы'}</small></td><td><PnlExplain data={data} row={row}>{row.amount===null?'Нет данных':helpMoney(row.amount)}</PnlExplain></td><td><PnlState row={row}/>{!row.complete&&<small className="fat-row-note">{row.issues?.[0]?.title??row.auto.issues?.[0]?.title??'Источник не подтверждён'}</small>}</td></tr>)}</tbody></table></div></section>
 <section className="fat-panel"><h2>Промежуточные итоги</h2>{data.totals.map(row=><Total key={row.key} row={row} data={data}/>)}</section>{data.blockers.length>0&&<p className="fat-notice">Для закрытия месяца осталось проверок: {data.blockers.length}. <Link className="fat-link" href={'/finance/pnl/readiness?month='+data.month}>Открыть полноту</Link></p>}</>;
}

function Total({row,data}:{row:PnlTotal;data:PnlReport}){return <details className={styles.total}><summary>{row.label}: <strong>{row.amount===null?'Не подтверждено':helpMoney(row.amount)}</strong></summary><TotalEvidence data={data} total={row}/></details>}

function Automatic({data}:{data:PnlReport}){return <><section className="fat-panel"><h2>Автоматическая форма</h2><p>Суммы подставляются из действующих расчётов и сохранённых источников за выбранный месяц. Ручные итоги сохраняются отдельно и не перезаписываются обновлением.</p><p>Себестоимость: {data.cost_method}. Стоимость партий, упаковку и доставку повторно не прибавляем.</p>{data.rows.map(row=><article className={styles.source} key={row.code}><div><h3>{row.label}</h3><p>{row.auto.source}</p><Link className="fat-link" href={pnlHref(row.auto.href,data,row.code)}>Открыть источник</Link><PnlIssues issues={row.auto.issues} data={data} code={row.code}/></div><div><strong><PnlExplain data={data} row={row}>{row.auto.amount===null?'Нет данных':helpMoney(row.auto.amount)}</PnlExplain></strong><p><Badge tone={row.auto.complete?'success':row.auto.amount===null?'danger':'warning'}>{row.auto.complete?'Источник заполнен':row.auto.amount===null?'Нет данных':'Частичные данные'}</Badge></p>{row.manual.mode!=='auto'&&<p>В P&L есть ручная сумма</p>}</div></article>)}</section>
 {data.bank_tax_payments!==null&&<p className="fat-notice">В журнале есть налоговые платежи: {helpMoney(data.bank_tax_payments)}. Это информация об оплате; начисленный налог P&L нужно подтвердить отдельно.</p>}</>}

function Readiness({data,saved}:{data:PnlReport;saved:(value:PnlReport)=>void}){
 const [action,setAction]=useState<'close'|'reopen'|null>(null),[reason,setReason]=useState('');
 const transition=useMutation({mutationFn:()=>api<PnlReport>('/pnl/'+data.month+'/'+action,'POST',{version:data.version,source_hash:data.source_hash,reason}),onSuccess:value=>{saved(value);setAction(null);setReason('')}});
 const history=useQuery({queryKey:['pnl-history',data.month,data.version],queryFn:()=>api<{items:{id:string;version:number;action:string;reason:string;created_at:string;snapshot:PnlReport|null}[]}>('/pnl/'+data.month+'/history')});
 return <><section className="fat-panel"><h2>Источники и полнота</h2>{data.quality.map(source=><article className={styles.source} key={source.key}><div><h3>{source.label}</h3><p>{source.description}</p><Link className="fat-link" href={source.href+(source.href.includes('/pnl')?'?month='+data.month:'')}>Проверить источник</Link></div><Badge tone={source.complete?'success':'warning'}>{source.complete?'Есть данные':'Нужна проверка'}</Badge></article>)}</section>
 <section className="fat-panel"><h2>Готовность P&L</h2>{data.status==='closed'?<p>Сохранён зафиксированный срез. Последующие загрузки не меняют закрытый отчёт.</p>:data.blockers.length?<ul>{data.blockers.map(b=><li key={b.key}>{b.title}</li>)}</ul>:<p>Все строки подтверждены, месяц завершён. Можно зафиксировать срез.</p>}{data.can_write&&<Button disabled={data.status!=='closed'&&!data.can_close} onClick={()=>{transition.reset();setAction(data.status==='closed'?'reopen':'close')}}>{data.status==='closed'?'Открыть корректировку':'Закрыть месяц'}</Button>}</section>
 <section className="fat-panel"><h2>История закрытия и корректировок</h2>{history.isPending?<Skeleton/>:history.error?<ErrorState error={history.error} retry={()=>void history.refetch()}/>:!history.data?.items.length?<p>Зафиксированных срезов пока нет.</p>:history.data.items.map(row=><details key={row.id}><summary>Версия {row.version} · {row.action==='close'?'Закрытие':'Открытие корректировки'} · {row.reason}</summary>{row.snapshot?<><p>Месяц {row.snapshot.month}. Срез сохранён отдельно от текущего черновика.</p>{row.snapshot.totals.map(total=><Total key={total.key} row={total} data={row.snapshot!}/>)}</>:<p role="alert">Целостность среза не подтверждена.</p>}</details>)}</section>
 <GuardedDialog open={!!action} title={action==='close'?'Закрытие месяца':'Корректировка закрытого месяца'} onOpenChange={open=>{if(!open)setAction(null)}}><GuardedForm draft={reason} busy={transition.isPending} clean={transition.isSuccess} error={transition.error} onSubmit={()=>transition.mutateAsync()} className={styles.form}><label>Основание или причина<textarea required minLength={3} maxLength={1000} value={reason} onChange={e=>{transition.reset();setReason(e.target.value)}}/></label><p>Закрытый срез сохраняется в истории. Корректировка создаётся отдельной версией.</p><Button disabled={transition.isPending}>Подтвердить {action==='close'?'закрытие':'корректировку'}</Button>{transition.error&&<ErrorState error={transition.error}/>}</GuardedForm></GuardedDialog></>;
}
