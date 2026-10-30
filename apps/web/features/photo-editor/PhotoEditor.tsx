'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import Image from 'next/image';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {selectedProduct,scopedHref} from '../../lib/productContext';
import {ProductScope} from '../products/ProductScope';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import {ImagePlus,Maximize2,Download,Check,ArrowUpRight,SlidersHorizontal,ArrowLeft,FolderOpen,X,PanelRight} from 'lucide-react';
import {useSession} from '../workspace/AppShell';
import {EntityHeader,Button,ErrorNote} from '../../ui';
import {api} from '../../lib/api';
import type {CatalogOption} from '../../components/PagedCatalogPicker';
import type {PhotoSelection} from './SourcePhotoPicker';
import {PromptImageStudio} from './PromptImageStudio';
import {PHOTOCRAFT_CHANNEL,isEditorMessage,normalizePhoto} from './image';
import styles from './PhotoEditor.module.css';
import {HelpHeading} from '../../ui/ContextHelp';
import {useConfirm} from '../../ui/Confirm';
import {useNotice} from '../../ui/Toast';
type Asset={id:string;sku_id:string;name:string;image_url:string;rights?:string;width:number;height:number};
type AssetPage={items:Asset[];has_more:boolean;next_cursor:string|null};
type Photo=Awaited<ReturnType<typeof normalizePhoto>>&{name:string};
export function PhotoEditor(){const user=useSession(),params=useSearchParams();return <EditorSession key={JSON.stringify(user)+'|'+(selectedProduct(params)??'choose')}/>;}
function EditorSession(){
 const confirm=useConfirm(),[toast,toastInline]=useNotice();
 const user=useSession(),params=useSearchParams(),selectedId=selectedProduct(params),writable=user.permissions.includes('design.write');
 const [sku,setSku]=useState<CatalogOption|null>(null),[page,setPage]=useState<AssetPage|null>(null),[cursor,setCursor]=useState<string|null>(null),[previous,setPrevious]=useState<(string|null)[]>([]),[revision,setRevision]=useState(0);
 const [source,setSource]=useState<Photo|null>(null),[result,setResult]=useState<Photo|null>(null),[documentId,setDocumentId]=useState(''),[ready,setReady]=useState(false),[delivered,setDelivered]=useState(false),[slow,setSlow]=useState(false);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[libraryError,setLibraryError]=useState(''),[notice,setNotice]=useState(''),[name,setName]=useState(''),[rights,setRights]=useState(''),[saved,setSaved]=useState(false),[savedAsset,setSavedAsset]=useState<string|null>(null);
 const [selection,setSelection]=useState<PhotoSelection|null>(null);
 const [panel,setPanel]=useState<'none'|'files'|'result'>('none');
 const frame=useRef<HTMLIFrameElement>(null),stage=useRef<HTMLDivElement>(null),viewport=useRef<HTMLDivElement>(null),drawer=useRef<HTMLDivElement>(null),epoch=useRef(0),active=useRef(true),pending=useRef(false),exportVersion=useRef(0);
 useEffect(()=>{if(source&&panel!=='none')drawer.current?.focus();},[source,panel]);
 const reset=useCallback(()=>{epoch.current++;exportVersion.current++;setSource(null);setResult(null);setReady(false);setDelivered(false);setSlow(false);setDocumentId('');setSaved(false);setSavedAsset(null);setError('');setNotice('');toast('');setName('');setRights('');setPanel('none');setSelection(null);},[toast]);
 useEffect(()=>{active.current=true;return()=>{active.current=false;};},[]);
 useEffect(()=>{
  if(!source)return;
  const warn=(event:BeforeUnloadEvent)=>event.preventDefault();
  const navigate=(event:MouseEvent)=>{const anchor=event.target instanceof Element?event.target.closest('a'):null;if(!anchor||anchor.download||anchor.target==='_blank'||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;const next=new URL(anchor.href,location.href);if(next.origin!==location.origin||next.pathname===location.pathname&&next.search===location.search)return;if(!window.confirm('Покинуть редактор? Несохранённые изменения будут потеряны.')){event.preventDefault();event.stopPropagation();}};
  window.addEventListener('beforeunload',warn);document.addEventListener('click',navigate,true);
  return()=>{window.removeEventListener('beforeunload',warn);document.removeEventListener('click',navigate,true);};
 },[source]);
 async function close(){if(await confirm({title:'Закрыть редактор?',description:'Несохранённые изменения будут потеряны.',confirmLabel:'Закрыть',danger:true}))reset();}
 function choose(value:CatalogOption|null){if(pending.current||source)return;reset();setSku(value);setPage(null);setCursor(null);setPrevious([]);setLibraryError('');const url=new URL(window.location.href);if(value)url.searchParams.set('designSku',value.id);else url.searchParams.delete('designSku');url.searchParams.delete('asset');window.history.replaceState(null,'',url.pathname+url.search);}
 const openPhoto=useCallback(async(blob:Blob|Extract<PhotoSelection,{kind:'file'}>['photo'],title:string,basis='')=>{
  if(pending.current)return;
  pending.current=true;setBusy(true);setError('');const token=++epoch.current;
  try{const photo='png' in blob?blob:await normalizePhoto(blob);if(!active.current||epoch.current!==token)return;setSource({...photo,name:title});setResult(null);setDocumentId(crypto.randomUUID());setReady(false);setDelivered(false);setSlow(false);setSaved(false);setSavedAsset(null);setPanel('none');setName((title.replace(/\.[^.]+$/,'')+' — редакция').slice(0,190));setRights(basis);setNotice('');toast('');}
  catch(e){if(active.current&&epoch.current===token)setError(e instanceof Error?e.message:'Не удалось открыть изображение.');}
  finally{pending.current=false;if(active.current)setBusy(false);}
 },[toast]);
 const openAsset=useCallback(async(asset:Asset)=>{
  if(pending.current)return;pending.current=true;setBusy(true);setError('');const token=epoch.current;
  try{const metadata=asset.rights!==undefined?asset:await api<Asset>('/design-read/assets/'+encodeURIComponent(asset.id),'GET',undefined,{timeoutMs:15000});if(metadata.sku_id!==asset.sku_id)throw Error('Изображение относится к другому товару.');if(!active.current||epoch.current!==token)return;const response=await fetch('/api/design/assets/'+encodeURIComponent(asset.id)+'/image',{cache:'no-store',signal:AbortSignal.timeout(30000)});if(!response.ok)throw Error('Фото недоступно. Обновите библиотеку.');const blob=await response.blob();if(!active.current||epoch.current!==token)return;pending.current=false;await openPhoto(blob,metadata.name,metadata.rights??'');}
  catch(e){if(active.current&&epoch.current===token)setError(e instanceof Error?e.message:'Не удалось загрузить фото.');}
  finally{pending.current=false;if(active.current)setBusy(false);}
 },[openPhoto]);
 useEffect(()=>{const params=new URLSearchParams(location.search),id=selectedProduct(params),assetId=params.get('asset');if(!id)return;let live=true;const token=epoch.current;const controller=new AbortController();
  api<CatalogOption>('/catalog-options/'+encodeURIComponent(id),'GET',undefined,{signal:controller.signal,timeoutMs:15000}).then(async value=>{if(!live||epoch.current!==token)return;setSku(value);if(assetId){const asset=await api<Asset>('/design-read/assets/'+encodeURIComponent(assetId),'GET',undefined,{signal:controller.signal,timeoutMs:15000});if(!live||epoch.current!==token)return;if(asset.sku_id!==id)throw Error('Изображение относится к другому товару.');await openAsset(asset);}}).catch(e=>{if(live&&epoch.current===token)setError(e instanceof Error?e.message:'Товар недоступен.');});return()=>{live=false;controller.abort();};
 },[openAsset]);
 useEffect(()=>{if(!sku)return;let live=true;const params=new URLSearchParams({sku_id:sku.id,limit:'8'});if(cursor)params.set('cursor',cursor);api<AssetPage>('/design/assets-page?'+params,'GET',undefined,{timeoutMs:15000}).then(value=>{if(live){setPage(value);setLibraryError('');}}).catch(e=>{if(live)setLibraryError(e.message);});return()=>{live=false;};},[sku,cursor,revision]);
 useEffect(()=>{if(!source||ready)return;const timer=setTimeout(()=>setSlow(true),45000);return()=>clearTimeout(timer);},[source,ready,documentId]);
 useEffect(()=>{
  if(!source)return;
  const receive=async(event:MessageEvent)=>{
   if(!isEditorMessage(event,frame.current?.contentWindow??null,location.origin,documentId))return;
   const data=event.data;
   if(data.type==='ready'){setReady(true);setSlow(false);const bytes=source.bytes.slice(0);frame.current?.contentWindow?.postMessage({channel:PHOTOCRAFT_CHANNEL,type:'open',documentId,bytes},location.origin,[bytes]);}
   if(data.type==='delivered')setDelivered(true);
   if(data.type==='export-error')setError(typeof data.message==='string'?data.message:'Не удалось получить экспорт.');
   if(data.type==='export'&&data.bytes instanceof ArrayBuffer&&data.bytes.byteLength<=32*1024*1024&&['image/png','image/jpeg','image/webp'].includes(data.mime)){
    const token=epoch.current,version=++exportVersion.current;
    try{const photo=await normalizePhoto(new Blob([data.bytes],{type:data.mime}));if(!active.current||epoch.current!==token||exportVersion.current!==version)return;setResult({...photo,name:'Результат PhotoCraft'});setPanel('result');setSaved(false);setSavedAsset(null);setNotice('Экспорт получен. Проверьте результат и сохраните его в товар.');toast('');setError('');}catch(e){if(active.current&&epoch.current===token)setError(e instanceof Error?e.message:'Не удалось обработать экспорт.');}
   }
  };window.addEventListener('message',receive);return()=>window.removeEventListener('message',receive);
 },[source,documentId,toast]);
 async function uploadResult(file:File|null){if(!file||!source||pending.current)return;pending.current=true;setBusy(true);setError('');const token=epoch.current;const version=++exportVersion.current;try{const photo=await normalizePhoto(file);if(active.current&&epoch.current===token&&version===exportVersion.current){setResult({...photo,name:file.name});setSaved(false);setSavedAsset(null);setNotice('Результат загружен. Сохраните его в товар.');toast('');}}catch(e){if(active.current&&epoch.current===token)setError(e instanceof Error?e.message:'Не удалось загрузить результат.');}finally{pending.current=false;if(active.current)setBusy(false);}}
 async function save(){if(!sku||!result||!writable||pending.current||saved)return;pending.current=true;setBusy(true);setError('');const token=epoch.current,version=exportVersion.current;try{const asset=await api<{id:string}>('/design/assets','POST',{sku_id:sku.id,name:name.trim(),rights:rights.trim(),png:result.png},{timeoutMs:60000});if(active.current&&epoch.current===token){if(version===exportVersion.current){setSaved(true);setSavedAsset(asset.id??null);}setRevision(v=>v+1);setCursor(null);setPrevious([]);setNotice('');toast('Новый вариант сохранён в библиотеке товара.');}}catch(e){if(active.current&&epoch.current===token)setError(e instanceof Error?e.message:'Не удалось сохранить.');}finally{pending.current=false;if(active.current)setBusy(false);}}
 async function selectFile(file:File){
  if(!sku||pending.current||source)return false;pending.current=true;setBusy(true);setError('');const token=++epoch.current;
  try{const photo=await normalizePhoto(file);if(active.current&&epoch.current===token){setSelection({kind:'file',photo:{...photo,name:file.name}});return true;}return false;}
  catch(error){if(active.current&&epoch.current===token)setError(error instanceof Error?error.message:'Не удалось подготовить фото.');return false;}
  finally{pending.current=false;if(active.current)setBusy(false);}
 }
 function openSelection(){if(!selection||!sku||pending.current)return;if(selection.kind==='asset')void openAsset(selection.asset);else void openPhoto(selection.photo,selection.photo.name);}
 const workspace=<div ref={stage} className={styles.workspace} data-editing={!!source} data-panel={panel}>
   <div className={styles.intro}><div><span className={styles.eyebrow}>Фото → правки → новая версия</span><HelpHeading as="h2" help={{id:'photo-editor-photo-editor.05ead821'}}>Доведите изображение до готовности</HelpHeading><p>Кадрирование, цвет, слои и текст — в одном рабочем пространстве.</p></div><Link className="fat-button fat-button-secondary" href={sku?scopedHref('/products/cards',sku.id,params):'/products/cards'}>Создать с ИИ <ArrowUpRight size={15}/></Link></div>
   {error&&<ErrorNote>{error}</ErrorNote>}{notice&&<p className="fat-notice" role="status">{notice}</p>}{toastInline}
   <div className={styles.layout}>
    <aside className={styles.sidebar} aria-label={source?(panel==='files'?'Исходное изображение':'Результат и сохранение'):'Подготовка изображения'}>{source&&<div className={styles.drawerHeader} ref={drawer} tabIndex={-1}><strong>{panel==='files'?'Исходное изображение':'Результат и сохранение'}</strong><Button size="small" variant="ghost" aria-label="Закрыть боковую панель" onClick={()=>setPanel('none')}><X size={18}/></Button></div>}
     <section className={styles.panel}><h3>{sku?.name}</h3><p className={styles.muted}>{sku?.code}</p>{source&&<div className={styles.sourcePreview}><Image unoptimized src={source.png} alt="Исходное фото" width={280} height={220}/><strong>{source.name}</strong><span>{source.width} × {source.height} · исходник</span></div>}<p className={styles.muted}>Чтобы выбрать другое фото, вернитесь к товару. Текущие правки нужно сначала сохранить.</p><Button variant="secondary" disabled={busy} onClick={close}>Выбрать другое фото</Button></section>
     <section className={styles.panel} data-help-anchor><span className={styles.step}>03 · Результат</span><HelpHeading as="h3" help={{id:'photo-editor-photo-editor.45513a89'}}>Сохранить в товар</HelpHeading>{result?<><Image className={styles.result} unoptimized src={result.png} alt="Результат редактирования" width={240} height={180}/><p className={styles.muted}>{result.width} × {result.height} · PNG</p></>:<p className={styles.muted}>В PhotoCraft выберите File → Export → Quick Export as PNG. Результат появится здесь.</p>}
      {source&&<label className={styles.fileButton}>Загрузить результат<input aria-label="Загрузить результат" type="file" accept="image/png,image/jpeg,image/webp" disabled={busy} onChange={e=>{void uploadResult(e.target.files?.[0]??null);e.target.value='';}}/></label>}
      {result&&<><label className={styles.field}>Название<input value={name} maxLength={200} disabled={busy} onChange={e=>setName(e.target.value)}/></label><label className={styles.field}>Права на изображение<textarea value={rights} maxLength={2000} disabled={busy} placeholder="Например: собственная фотография товара" onChange={e=>setRights(e.target.value)}/></label><Button disabled={!writable||busy||saved||name.trim().length<2||rights.trim().length<3} onClick={()=>void save()}>{saved?<Check size={16}/>:<Download size={16}/>} {saved?'Сохранено':busy?'Сохраняем…':'Сохранить новую версию'}</Button>{saved&&savedAsset&&sku&&<Link className="fat-button fat-button-secondary" href={scopedHref('/products/designer',sku.id,params)+'&studio=sources&asset='+encodeURIComponent(savedAsset)}>Открыть в библиотеке товара</Link>}</>}
      <p className={styles.footnote}>{writable?'Исходник остаётся в библиотеке. Сохраняется отдельный PNG до 2000 × 2000.':'Для сохранения требуется право на изменение дизайна.'}</p>
     </section>
    </aside>
    <div className={styles.editor}>
     <div className={styles.toolbar}><div className={styles.documentTitle}>{source?<><Button size="small" variant="ghost" disabled={busy} onClick={close} aria-label="Вернуться к товару"><ArrowLeft size={18}/></Button><div><strong title={source.name}>{source.name}</strong><span>{sku?.code} · {source.width} × {source.height}</span></div></>:<><SlidersHorizontal size={17}/><strong>PhotoCraft</strong></>}</div><div className={styles.toolbarActions}>{source&&<><Button size="small" variant="secondary" aria-pressed={panel==='files'} onClick={()=>setPanel(value=>value==='files'?'none':'files')}><FolderOpen size={16}/><span>Исходник</span></Button><Button size="small" variant={result?'primary':'secondary'} aria-pressed={panel==='result'} onClick={()=>setPanel(value=>value==='result'?'none':'result')}><PanelRight size={16}/><span>{saved?'Версия сохранена':result?'Сохранить результат':'Результат'}</span></Button></>}<Button size="small" variant="ghost" disabled={!source} onClick={()=>{if(!stage.current?.requestFullscreen){setError('Полноэкранный режим недоступен в этом браузере.');return;}void stage.current.requestFullscreen().catch(()=>setError('Полноэкранный режим недоступен в этом браузере.'));}} aria-label="Редактор на весь экран"><Maximize2 size={16}/></Button></div></div>
     {source?<><div className={styles.canvasViewport} ref={viewport}><iframe key={documentId} ref={frame} title="PhotoCraft — редактор изображения" src="/vendor/photocraft/index.html" allow="fullscreen; clipboard-read; clipboard-write" allowFullScreen/></div><label className={styles.mobilePan}><span>Инструменты · Холст · Слои</span><input aria-label="Положение рабочей области" type="range" min="0" max="100" defaultValue="0" onChange={event=>{const area=viewport.current;if(area)area.scrollLeft=(area.scrollWidth-area.clientWidth)*Number(event.target.value)/100;}}/></label>{slow&&<div className={styles.slow} role="alert">Загрузка занимает больше времени. <Button variant="secondary" onClick={()=>{setReady(false);setDelivered(false);setSlow(false);setDocumentId(crypto.randomUUID());}}>Перезапустить</Button></div>}<div className={styles.editorHint}><span className={styles.status} data-ready={ready}>{ready?'Редактор готов':'Загрузка редактора…'}</span><span>{delivered?'Фото передано в редактор · Экспорт: File → Export → Quick Export as PNG':'Передаём исходное фото…'}</span><span className={styles.mobileHint}>Для работы с панелями поверните экран горизонтально.</span></div></>:<div className={styles.empty}><div className={styles.emptyIcon}><ImagePlus size={34}/></div><span className={styles.eyebrow}>02 · Редактирование</span><HelpHeading as="h3" help={{id:'photo-editor-photo-editor.8f1d6e23'}}>Начните с изображения</HelpHeading><p>Выберите товар и откройте фото из библиотеки или загрузите файл с компьютера.</p><div className={styles.tools}><span>Кадрирование</span><span>Цвет и свет</span><span>Текст и слои</span></div></div>}
    </div>
   </div>
  </div>;
 return <>
  <EntityHeader title="Изображения" description="Создавайте картинки по описанию и изменяйте фотографии с помощью ИИ."/>
  {selectedId&&<ProductScope sku={selectedId}/>}
  {source?<DialogPrimitive.Root open onOpenChange={value=>{if(!value)close();}}><DialogPrimitive.Portal><DialogPrimitive.Overlay className={styles.focusOverlay}/><DialogPrimitive.Content onOpenAutoFocus={event=>{const target=stage.current?.querySelector<HTMLElement>('button:not([data-context-help]):not(:disabled),a[href],input:not(:disabled)');if(target){event.preventDefault();target.focus()}}} className={'fat '+styles.focusMode} aria-describedby={undefined} onEscapeKeyDown={event=>{event.preventDefault();setPanel('none');}}><DialogPrimitive.Title className="fat-sr">Редактор изображения · PhotoCraft</DialogPrimitive.Title>{workspace}</DialogPrimitive.Content></DialogPrimitive.Portal></DialogPrimitive.Root>:<>{error&&<ErrorNote>{error}</ErrorNote>}{notice&&<p className="fat-notice" role="status">{notice}</p>}{toastInline}<PromptImageStudio writable={writable} onGenerated={asset=>{setSelection({kind:'asset',asset});setRevision(value=>value+1);setPage(null);setCursor(null);setPrevious([]);}} onOpenAsset={asset=>void openAsset(asset)} sku={sku} busy={busy} canChoose={user.permissions.includes('catalog.read')} page={page} libraryError={libraryError} selection={selection} onChoose={choose} onUpload={selectFile} onSelect={asset=>{if(!pending.current){setSelection({kind:'asset',asset});setError('');}}} onOpen={openSelection} onRefresh={()=>setRevision(value=>value+1)} canBack={previous.length>0} onBack={()=>{setPage(null);setCursor(previous.at(-1)??null);setPrevious(value=>value.slice(0,-1));}} onNext={()=>{if(page?.next_cursor){setPage(null);setPrevious(value=>[...value,cursor]);setCursor(page.next_cursor);}}}/></>}
 </>;
}
