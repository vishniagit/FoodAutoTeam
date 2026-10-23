'use client';
import {useEffect,useRef,useState} from 'react';
import Image from 'next/image';
import {ImagePlus,Package,ArrowRight,Upload,RefreshCw,Check,ImageIcon} from 'lucide-react';
import type {CatalogOption} from '../../components/PagedCatalogPicker';
import {Button} from '../../ui';
import {CatalogChooser} from './CatalogChooser';
import type {normalizePhoto} from './image';
import styles from './SourcePhotoPicker.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
export type PhotoAsset={id:string;sku_id:string;name:string;image_url:string;rights?:string;width:number;height:number};
export type PhotoSelection={kind:'asset';asset:PhotoAsset}|{kind:'file';photo:Awaited<ReturnType<typeof normalizePhoto>>&{name:string}};
export type SourcePhotoPickerProps={sku:CatalogOption|null;busy:boolean;canChoose:boolean;page:{items:PhotoAsset[];has_more:boolean;next_cursor:string|null}|null;libraryError:string;selection:PhotoSelection|null;onChoose:(sku:CatalogOption)=>void;onUpload:(file:File)=>void|Promise<boolean>;onSelect:(asset:PhotoAsset)=>void;onOpen:()=>void;onRefresh:()=>void;canBack:boolean;onBack:()=>void;onNext:()=>void};
export function SourcePhotoPicker({sku,busy,canChoose,page,libraryError,selection,onChoose,onUpload,onSelect,onOpen,onRefresh,canBack,onBack,onNext}:SourcePhotoPickerProps){
 const preview=useRef<HTMLElement>(null);
 useEffect(()=>{if(selection&&window.innerWidth<=900){preview.current?.scrollIntoView?.({behavior:'smooth',block:'start'});preview.current?.focus({preventScroll:true});}},[selection]);
 const [chooser,setChooser]=useState(false),[dragging,setDragging]=useState(false);
 const photo=selection?.kind==='asset'?{url:selection.asset.image_url,name:selection.asset.name,width:selection.asset.width,height:selection.asset.height}:selection?.kind==='file'?{url:selection.photo.png,name:selection.photo.name,width:selection.photo.width,height:selection.photo.height}:null;
 const fileInput=<input type="file" accept="image/png,image/jpeg,image/webp" aria-label="Загрузить исходное фото" disabled={!sku||busy} onChange={event=>{const file=event.target.files?.[0];if(file)onUpload(file);event.target.value='';}}/>;
 return <div className={styles.preparation} aria-label="Выбор исходного фото">
  <section className={styles.productBar} aria-label="Товар для фото"><div className={styles.productIcon}><Package size={22}/></div><div className={styles.productInfo}><span>Товар</span><strong>{sku?.name??'Выберите товар для редактирования'}</strong><small>{sku?sku.code:'Изображения и готовая версия будут связаны с этим товаром'}</small></div><Button variant="secondary" disabled={!canChoose||busy} onClick={()=>setChooser(true)}>{sku?'Сменить товар':'Выбрать товар'}</Button></section>
  {!canChoose&&<p role="alert">Для выбора товара требуется доступ к каталогу.</p>}
  <div className={styles.photoLayout}>
   <section data-ui="panel" className={styles.library} aria-label="Исходные изображения"><header className={styles.sectionHeader}><div><HelpHeading as="h2" help={{id:'photo-editor-source-photo-picker.e651a5d9'}}>Исходное фото</HelpHeading><p>{sku?'Загрузите файл или выберите изображение из библиотеки.':'Сначала выберите товар, затем добавьте его изображение.'}</p></div>{sku&&<Button variant="ghost" size="small" disabled={busy} onClick={onRefresh} aria-label="Обновить библиотеку"><RefreshCw size={16}/></Button>}</header>
    <div className={styles.dropzone} data-dragging={dragging} data-disabled={!sku||busy} onDragOver={event=>{event.preventDefault();if(sku&&!busy)setDragging(true);}} onDragLeave={()=>setDragging(false)} onDrop={event=>{event.preventDefault();setDragging(false);const file=event.dataTransfer.files[0];if(sku&&!busy&&file)onUpload(file);}}><Upload size={26}/><strong>{busy?'Подготавливаем изображение…':'Перетащите фотографию сюда'}</strong><span>PNG, JPEG или WebP · до 32 МБ</span><label className={styles.uploadButton}>Выбрать файл{fileInput}</label></div>
    {sku&&<><div className={styles.libraryHeading}><HelpHeading as="h3" help={{id:'photo-editor-source-photo-picker.05aeec47'}}>Библиотека товара</HelpHeading><span>{page?page.items.length+' на этой странице':''}</span></div>{libraryError?<div className={styles.message} role="alert"><p>{libraryError}</p><Button variant="secondary" size="small" onClick={onRefresh}>Повторить загрузку</Button></div>:!page?<p className={styles.message} role="status">Загружаем изображения…</p>:page.items.length===0?<div className={styles.noImages}><ImageIcon size={22}/><div><strong>В библиотеке пока нет фото</strong><p>Загрузите фотографию через область выше.</p></div></div>:<div className={styles.gallery}>{page.items.map(asset=><button type="button" key={asset.id} title={asset.name} aria-label={'Выбрать фото: '+asset.name} aria-pressed={selection?.kind==='asset'&&selection.asset.id===asset.id} disabled={busy} onClick={()=>onSelect(asset)}><div className={styles.thumbnail}><Image unoptimized src={asset.image_url} alt="" width={240} height={200}/>{selection?.kind==='asset'&&selection.asset.id===asset.id&&<span className={styles.selectedBadge}><Check size={14}/></span>}</div><strong>{asset.name}</strong><span>{asset.width} × {asset.height}</span></button>)}</div>}
    {(canBack||page?.has_more)&&<nav className={styles.pagination} aria-label="Страницы изображений"><Button size="small" variant="secondary" disabled={!canBack||busy} onClick={onBack}>Назад</Button><Button size="small" variant="secondary" disabled={!page?.has_more||busy} onClick={onNext}>Далее</Button></nav>}</>}
   </section>
   <section data-ui="panel" ref={preview} tabIndex={-1} className={styles.preview} aria-label="Предпросмотр исходного фото" data-help-anchor><header><HelpHeading as="h2" help={{id:'photo-editor-source-photo-picker.5d092ca8'}}>Предпросмотр</HelpHeading><span>{selection?.kind==='file'?'Файл с компьютера':selection?'Из библиотеки':'Фото не выбрано'}</span></header>{photo?<><div className={styles.previewImage}><Image unoptimized src={photo.url} alt="Выбранное исходное фото" width={420} height={420}/></div><div className={styles.photoInfo}><strong>{photo.name}</strong><span>{photo.width} × {photo.height} пикселей</span></div></>:<div className={styles.previewEmpty}><ImagePlus size={36}/><strong>Здесь появится ваше фото</strong><p>Выберите изображение слева, чтобы рассмотреть его перед открытием.</p></div>}
    <Button disabled={!selection||busy} onClick={onOpen}>{busy?'Подготавливаем…':'Открыть в PhotoCraft'}<ArrowRight size={16}/></Button><p className={styles.previewNote}>Изменения сохраняются новой версией. Исходное изображение остаётся без изменений.</p>
   </section>
  </div>
  {chooser&&<CatalogChooser onClose={()=>setChooser(false)} onChoose={value=>{onChoose(value);setChooser(false);}}/>}
 </div>;
}
