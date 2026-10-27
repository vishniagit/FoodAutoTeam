import {money,timestamp} from '../../lib/format';
import styles from './Competition.module.css';
type Point={id:string;observed_at:string;price:string;own_price:string|null;condition:string;available:boolean|null};

export function CompetitionHistoryChart({points,ownQuantity,rivalQuantity,unit}:{points:Point[];ownQuantity:string;rivalQuantity:string;unit:string}){
 const data=points.map(p=>({...p,at:Date.parse(p.observed_at),rival:Number(p.price)/Number(rivalQuantity),own:p.own_price===null?null:Number(p.own_price)/Number(ownQuantity)})).filter(p=>Number.isFinite(p.at)&&Number.isFinite(p.rival)).sort((a,b)=>a.at-b.at);
 if(data.length<2)return <p className="fat-muted">График появится после двух наблюдений.</p>;
 const values=data.flatMap(p=>p.own===null?[p.rival]:[p.rival,p.own]),min=Math.min(...values),max=Math.max(...values),padding=Math.max((max-min)*.15,max*.05,1),low=Math.max(0,min-padding),high=max+padding;
 const first=data[0].at,last=data[data.length-1].at,x=(at:number)=>55+(at-first)/Math.max(1,last-first)*475,y=(value:number)=>195-(value-low)/(high-low)*165;
 const rival=data.map((p,i)=>(i?'L':'M')+x(p.at)+','+y(p.rival)).join(' ');
 const own=data.map((p,i)=>p.own===null?'':(i>0&&data[i-1].own!==null?'L':'M')+x(p.at)+','+y(p.own)).join(' ');
 return <figure className={styles.chart}><figcaption>История цены за {unit}</figcaption><svg viewBox="0 0 560 225" role="img" aria-label={'График цены конкурента и нашей цены покупателя за '+unit}>
 {[low,(low+high)/2,high].map(value=><g key={value}><line x1="55" x2="540" y1={y(value)} y2={y(value)} stroke="currentColor" opacity=".12"/><text x="49" y={y(value)+4} textAnchor="end" fill="currentColor" fontSize="11">{value.toLocaleString('ru-RU',{maximumFractionDigits:2})}</text></g>)}
 <path d={rival} fill="none" stroke="var(--chart-4)" strokeWidth="2.5"/><path d={own} fill="none" stroke="var(--chart-1)" strokeWidth="2" strokeDasharray="5 3"/>
 {data.map(p=><g key={p.id}><circle cx={x(p.at)} cy={y(p.rival)} r="4" fill={p.available===true&&p.condition==='regular'?'var(--chart-4)':'var(--color-white)'} stroke="var(--chart-4)" strokeWidth="2"><title>{timestamp(p.observed_at)} · конкурент {money(p.rival)} / {unit} · {p.condition==='regular'?'общедоступная цена':'карта / подписка'}{p.available!==true?' · наличие не подтверждено':''}</title></circle>{p.own!==null&&<circle cx={x(p.at)} cy={y(p.own)} r="3" fill="var(--chart-1)"><title>{timestamp(p.observed_at)} · наша цена {money(p.own)} / {unit}</title></circle>}</g>)}
 </svg><div className={styles.chartLegend}><span>Синяя — конкурент</span><span>Пунктир — наша цена покупателя</span></div><div className={styles.chartLegend}><span>{timestamp(data[0].observed_at)}</span><span>{timestamp(data[data.length-1].observed_at)}</span></div><p className="fat-muted">Цены за единицу, без доставки. Пустые точки — особые условия или неподтверждённое наличие; такие наблюдения исключены из итогового сравнения.</p></figure>;
}
