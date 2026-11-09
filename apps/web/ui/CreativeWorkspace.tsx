import type {ReactNode} from 'react';
import {Package} from 'lucide-react';
import styles from './CreativeWorkspace.module.css';

/** The same product boundary precedes every creative composer. */
export function CreativeProduct({label,name,code,identity,action}:{label:string;name?:string;code?:string;identity?:ReactNode;action:ReactNode}){
 return <section className={styles.product} aria-label={label} data-ui="creative-product">
  <div className={styles.identity}>{identity??<div className={styles.productData}><Package size={20} aria-hidden="true"/><div><span>{label}</span><strong>{name??'Выберите товар'}</strong>{code&&<small>{code}</small>}</div></div>}</div>
  <div className={styles.productActions}>{action}</div>
 </section>;
}
