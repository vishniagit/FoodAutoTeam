'use client';
import Link from 'next/link';
import {TriangleAlert} from 'lucide-react';
import {Button} from '../../ui';

/** A page that crashed while rendering: the shell stays, the page offers a retry. */
export default function PageError({error,retry}:{error:Error&{digest?:string};retry:()=>void}){
 return <section className="fat-error-state" role="alert">
  <div className="fat-error-icon"><TriangleAlert size={22} aria-hidden="true"/></div>
  <div>
   <h2>Страница не открылась</h2>
   <p>Произошла ошибка при показе страницы. Данные не изменились. Повторите попытку; если ошибка повторится, сообщите администратору код ниже.</p>
   <p><small>Код: {error.digest??'—'}</small></p>
   <div className="fat-empty-actions"><Button type="button" variant="secondary" onClick={()=>retry()}>Повторить</Button><Link className="fat-button" href="/">На главную</Link></div>
  </div>
 </section>;
}
