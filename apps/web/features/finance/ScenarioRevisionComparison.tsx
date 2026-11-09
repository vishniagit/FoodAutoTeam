'use client';
import {useQuery} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {money} from '../../lib/format';
import {ErrorState,Skeleton} from '../../ui';
import {economyRoot,type ScenarioRevision} from './productEconomics';
import s from './ProductEconomics.module.css';
type Comparison={baseline_name:string;name:string;rows:{code:string;label:string;before:string|null;after:string|null;delta:string|null}[]};
export function ScenarioRevisionComparison({revision}:{revision:ScenarioRevision}){
 const baseline=revision.snapshot.copied_from??revision.snapshot.previous_revision_id;
 const query=useQuery({queryKey:['scenario-comparison',revision.id,baseline],enabled:!!baseline,queryFn:()=>api<Comparison>(economyRoot+'/scenarios/'+revision.id+'/comparison?baseline_id='+encodeURIComponent(baseline!))});
 if(!baseline)return null;
 return <details className={s.panel}><summary>Сравнение с исходным сценарием</summary>{query.isPending?<Skeleton/>:query.error||!query.data?<ErrorState error={query.error}/>:<div className={s.scroll}><table className={s.table}><caption>{query.data.baseline_name} → {query.data.name}</caption><thead><tr><th>Статья</th><th>В исходном</th><th>В этом сценарии</th><th>Разница</th></tr></thead><tbody>{query.data.rows.map(row=><tr key={row.code}><th scope="row">{row.label}</th><td>{money(row.before)}</td><td>{money(row.after)}</td><td>{money(row.delta)}</td></tr>)}</tbody></table></div>}</details>;
}
