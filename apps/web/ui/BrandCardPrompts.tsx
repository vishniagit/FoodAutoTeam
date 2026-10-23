'use client';
import {useEffect,useRef,useState} from 'react';
import Image from 'next/image';
import {Button} from './index';
import {api} from '../lib/api';
import styles from './BrandCardPrompts.module.css';

type BrandReference={id:string;name:string;image_url:string;width:number;height:number};
export type BrandPrompt={kind:'hero'|'features'|'lifestyle';title:string;description:string;text:string};
export const brandPrompts:BrandPrompt[]=[
 {kind:'hero',title:'Главная карточка',description:'Товар крупно, светлый фон и мягкая тень.',text:'Создай главную карточку товара: товар крупно на светлом фоне, мягкий дневной свет и аккуратная тень. Сохрани настоящую упаковку, логотип SLIM TEAM и надписи с базовой карточки. Не добавляй неподтверждённые свойства, цены или скидки.'},
 {kind:'features',title:'Инфографика',description:'Товар и короткие подписи с исходной карточки.',text:'Создай понятную инфографику с товаром и двумя-тремя короткими подписями, которые уже есть на базовой карточке. Сохрани логотип SLIM TEAM, фирменные цвета и реальную упаковку. Не придумывай состав, массу, свойства или сертификаты.'},
 {kind:'lifestyle',title:'В окружении',description:'Продукт на столе при утреннем свете.',text:'Покажи товар на кухонном столе при мягком утреннем свете, в чистой спокойной композиции. Сохрани внешний вид продукта, упаковку, настоящий логотип SLIM TEAM и надписи с базовой карточки. Не меняй размер упаковки и не добавляй новые обещания.'},
];
type BaseCard={available:boolean;brand_supported:boolean;photo_url:string|null};
type Props={sku:{id:string;version:number};disabled:boolean;referenceCount:number;keepLogo:boolean;onKeepLogo:(value:boolean)=>void;onApply:(value:BrandPrompt)=>void;onReference:(value:BrandReference)=>void;onChooseReference:()=>void;onBusy:(busy:boolean)=>void};
export function BrandCardPrompts(props:Props){return <BrandCardSession key={props.sku.id+':'+props.sku.version} {...props}/>;}
function BrandCardSession({sku,disabled,referenceCount,keepLogo,onKeepLogo,onApply,onReference,onChooseReference,onBusy}:Props){
 const [card,setCard]=useState<BaseCard|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0);
 const alive=useRef(true),pending=useRef(false);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 useEffect(()=>{const controller=new AbortController();api<BaseCard>('/design/packaging-ai/base-card?'+new URLSearchParams({sku_id:sku.id}),'GET',undefined,{signal:controller.signal,timeoutMs:15000}).then(value=>{if(!controller.signal.aborted){setCard(value);setError('');}}).catch(error=>{if(!controller.signal.aborted)setError(error instanceof Error?error.message:'Не удалось получить базовую карточку.');});return()=>controller.abort();},[sku.id,sku.version,revision]);
 async function addBase(){
  if(disabled||pending.current||!card?.available||referenceCount>=3)return;
  pending.current=true;setBusy(true);onBusy(true);setError('');
  try{const asset=await api<BrandReference>('/design/packaging-ai/base-card','POST',{sku_id:sku.id,sku_version:sku.version},{timeoutMs:45000});if(alive.current)onReference(asset);}
  catch(error){if(alive.current)setError(error instanceof Error?error.message:'Не удалось добавить базовую карточку.');}
  finally{pending.current=false;if(alive.current){setBusy(false);onBusy(false);}}
 }
 if(!card)return error?<p className={styles.hint}>Базовая карточка не загружена. <Button size="small" variant="ghost" disabled={disabled} onClick={()=>{setCard(null);setError('');setRevision(value=>value+1);}}>Повторить</Button></p>:null;
 if(!card.brand_supported)return null;
 return <section className={styles.panel} aria-label="Базовые промпты SlimTeam">
  <h3>Базовые промпты SlimTeam</h3><p className={styles.hint}>Выберите основу задания. Логотип, его цвета и пропорции сохраняются по фотографии товара.</p>
  <div className={styles.templates}>{brandPrompts.map(preset=><button key={preset.kind} type="button" aria-label={'Шаблон SlimTeam: '+preset.title} disabled={disabled} onClick={()=>onApply(preset)}><strong>{preset.title}</strong><span>{preset.description}</span></button>)}</div>
  <HelpField help={{id:'design.logo'}} className={styles.logo}><input type="checkbox" checked={keepLogo} disabled={disabled} onChange={event=>onKeepLogo(event.target.checked)}/><span>Сохранять логотип SlimTeam с референса</span></HelpField>
  {card.available&&card.photo_url?<div className={styles.base}><Image unoptimized src={card.photo_url} width={64} height={80} alt="Базовая карточка SlimTeam из каталога"/><div><strong>Базовая карточка из каталога</strong><span>Товар, упаковка и логотип для ИИ</span><Button size="small" variant="secondary" disabled={disabled||referenceCount>=3} onClick={()=>void addBase()}>{busy?'Загружаем…':'Добавить базовую карточку'}</Button></div></div>:<p className={styles.hint}>В каталоге нет базового фото. Выберите карточку с логотипом из библиотеки или загрузите своё изображение.</p>}
  <Button size="small" variant="ghost" disabled={disabled} onClick={onChooseReference}>Выбрать другое фото с логотипом</Button>
  {keepLogo&&referenceCount===0&&<p className={styles.hint}>Добавьте базовую карточку или своё фото с логотипом перед запуском.</p>}
  {referenceCount>=3&&<p className={styles.hint}>Выбраны три референса. Уберите один, чтобы добавить базовую карточку.</p>}
  {error&&<p className={styles.error} role="alert">{error}</p>}
 </section>;
}

import {HelpField} from './ContextHelp';
