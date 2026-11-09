import type {ReactNode} from 'react';
import styles from './ChartData.module.css';

export type ChartDataRow={key:string;label:ReactNode;value:ReactNode;note?:ReactNode};
/** The numbers behind a chart as a list: readable by screen readers and on any width. */
export function ChartData({rows,summary='Данные графика'}:{rows:ChartDataRow[];summary?:string}){
 if(!rows.length)return null;
 return <details open className={styles.details} data-ui="chart-data"><summary>{summary}</summary><ul>{rows.map(row=><li key={row.key}><span>{row.label}</span><strong>{row.value}{row.note&&<small>{row.note}</small>}</strong></li>)}</ul></details>;
}
