import Link from 'next/link';
import {Inbox} from 'lucide-react';
import styles from './NotFound.module.css';

export default function NotFound(){
 return <main className={'fat fat-not-found '+styles.page}>
  <section className="fat-empty" data-ui="empty-state">
   <div className="fat-empty-icon"><Inbox size={20} aria-hidden="true"/></div>
   <div className="fat-empty-body">
    <h1>Страница не найдена</h1>
    <p>Ссылка устарела или в адресе опечатка. Нужный раздел можно найти через поиск на главной (Ctrl K).</p>
    <div className="fat-empty-actions"><Link className="fat-button fat-button-primary" href="/">На главную</Link></div>
   </div>
  </section>
 </main>;
}
