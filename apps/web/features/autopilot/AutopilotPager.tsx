import {Button} from '../../ui';
import type {PageInfo} from './model';
import styles from '../discovery/Research.module.css';
export function AutopilotPager({page,setOffset,label='Страницы действий'}:{page:PageInfo;setOffset:(offset:number)=>void;label?:string}){
 if(page.total<=page.limit&&!page.offset)return null;
 return <nav className={styles.actions} aria-label={label}><Button variant="secondary" disabled={!page.offset} onClick={()=>setOffset(Math.max(0,page.offset-page.limit))}>Назад</Button><span>{page.offset+1}–{Math.min(page.offset+page.limit,page.total)} из {page.total}</span><Button variant="secondary" disabled={!page.has_more} onClick={()=>setOffset(page.offset+page.limit)}>Далее</Button></nav>;
}
