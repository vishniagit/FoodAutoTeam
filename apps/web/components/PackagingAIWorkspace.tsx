'use client';
import {useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useSearchParams} from 'next/navigation';
import {selectedProduct,scopedHref} from '../lib/productContext';
import Image from 'next/image';
import {Sparkles,LoaderCircle,RotateCcw,Download,Copy,ImagePlus,Check} from 'lucide-react';
import {api} from '../lib/api';
import type {User} from '../lib/types';
import {PagedCatalogPicker,type CatalogOption} from './PagedCatalogPicker';
import {Button,Dialog,Select} from '../ui';
import styles from './PackagingAIWorkspace.module.css';
import {ContextHelp,HelpHeading} from '../ui/ContextHelp';

type Asset={id:string;name:string;image_url:string|null;width:number;height:number};
type Page={items:Asset[];has_more:boolean;next_cursor:string|null};
type Project={id:string;title:string;image_url:string;version:number;result_asset_id:string;status?:string;deliverable?:string;card_kind?:string};
type Result={projects:Project[];reused:boolean};
type Brief={prompt:string;warnings:string[];reference_count:number;mode:string;variants:number};
type History={items:Project[];has_more:boolean;next_offset:number|null};
type Run={state:'queued'|'running'|'failed'|'done';error?:string|null;started_at?:number|null};
type CodexRequest={request_id:string;status:'waiting_for_codex'|'completed'|'needs_update';projects:Project[];deliverable?:string;input?:{variants?:number};run?:Run|null};
const packNames:Record<string,string>={pouch:'Дой-пак',box:'Коробка',jar:'Банка',bottle:'Бутылка',label:'Этикетка'};
const styleNames:Record<string,string>={natural:'Натуральный',minimal:'Минимализм',premium:'Премиальный',bright:'Яркий'};
const cardKinds=[{key:'hero',title:'Главное фото',note:'Товар крупно, чистый фон'},{key:'features',title:'Инфографика',note:'Особенности и короткие подписи'},{key:'lifestyle',title:'Фото в окружении',note:'Атмосфера и сценарий использования'}];
const variantWord=(n:number)=>n===1?'вариант':'варианта';
const clock=(seconds:number)=>Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');

export function PackagingAIWorkspace(props:{user:User;notify:(message:string)=>void;cardStudio?:boolean}){
 const params=useSearchParams(),routeSku=selectedProduct(params);
 const [identity,setIdentity]=useState({user:props.user,generation:0});
 if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <Session key={identity.generation+'|'+JSON.stringify(props.user.permissions)+'|'+(routeSku??'choose')} {...props}/>;
}
function Session({user,notify,cardStudio=false}:{user:User;notify:(message:string)=>void;cardStudio?:boolean}){
 const alive=useRef(false),pending=useRef(false),requestId=useRef<string|null>(null),selectionVersion=useRef(0);
 useLayoutEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const current=useCallback(()=>alive.current&&user.permissions.includes('design.read'),[user]);
 const writable=user.permissions.includes('design.write');
 const [sku,setSku]=useState<CatalogOption|null>(null),[selected,setSelected]=useState<Asset[]>([]);
 const [page,setPage]=useState<Page|null>(null),[cursor,setCursor]=useState<string|null>(null),[previous,setPrevious]=useState<(string|null)[]>([]),[revision,setRevision]=useState(0);
 const [configured,setConfigured]=useState<boolean|null>(null),[statusError,setStatusError]=useState(''),[libraryError,setLibraryError]=useState('');
 const [codexAvailable,setCodexAvailable]=useState(false),[codexAutorun,setCodexAutorun]=useState(false),[engine,setEngine]=useState<'api'|'codex'>('api'),[codexRequest,setCodexRequest]=useState<CodexRequest|null>(null),[codexError,setCodexError]=useState('');
 const [now,setNow]=useState(()=>Date.now());
 const [busy,setBusy]=useState(false),[progress,setProgress]=useState(''),[error,setError]=useState(''),[result,setResult]=useState<Result|null>(null);
 const [operation,setOperation]=useState<'upload'|'generate'|'run'|null>(null),[fileError,setFileError]=useState('');
 const [mode,setMode]=useState<'create'|'refine'>('create'),[audience,setAudience]=useState(''),[palette,setPalette]=useState(''),[material,setMaterial]=useState(''),[preserve,setPreserve]=useState('');
 const [brief,setBrief]=useState<(Brief&{key:string})|null>(null),[briefLoading,setBriefLoading]=useState(false),[briefError,setBriefError]=useState(''),[customPrompt,setCustomPrompt]=useState<string|null>(null),[editedFor,setEditedFor]=useState('');
 const [history,setHistory]=useState<History|null>(null),[historyOffset,setHistoryOffset]=useState(0),[historyError,setHistoryError]=useState(''),[elapsed,setElapsed]=useState(0);
 const [filePreview,setFilePreview]=useState('');const setupSection=useRef<HTMLElement>(null),resultsSection=useRef<HTMLElement>(null);
 const [pickerOpen,setPickerOpen]=useState(true),[libraryOpen,setLibraryOpen]=useState(false),[previewProject,setPreviewProject]=useState<Project|null>(null),[copied,setCopied]=useState(false);
 const [deliverable,setDeliverable]=useState<'mockup'|'artwork'|'product_card'>(cardStudio?'product_card':'mockup'),[widthMm,setWidthMm]=useState(120),[heightMm,setHeightMm]=useState(200),[frontText,setFrontText]=useState('');
 const [cardKind,setCardKind]=useState('hero');
 const [packaging,setPackaging]=useState('pouch'),[style,setStyle]=useState('natural'),[instructions,setInstructions]=useState(''),[variants,setVariants]=useState(1),[rights,setRights]=useState('Собственное фото компании');
 const [file,setFile]=useState<File|null>(null);const fileInput=useRef<HTMLInputElement>(null);
 useEffect(()=>{const identity=selectedProduct(new URLSearchParams(window.location.search));if(!identity)return;let active=true;const version=selectionVersion.current;const controller=new AbortController();api<CatalogOption>('/catalog-options/'+encodeURIComponent(identity),'GET',undefined,{signal:controller.signal,timeoutMs:15000}).then(option=>{if(active&&current()&&version===selectionVersion.current){selectionVersion.current++;setSku(option);setPickerOpen(false);}}).catch(e=>{if(active&&current()&&version===selectionVersion.current)setError('Не удалось восстановить выбранный товар: '+(e instanceof Error?e.message:'Товар недоступен'));});return()=>{active=false;controller.abort();};},[current]);
 useEffect(()=>()=>{if(filePreview)URL.revokeObjectURL(filePreview);},[filePreview]);
 useEffect(()=>{if(!busy)return;const started=Date.now();const timer=setInterval(()=>setElapsed(Math.floor((Date.now()-started)/1000)),1000);return()=>clearInterval(timer);},[busy]);
 useEffect(()=>{let active=true;api<{configured:boolean;codex_available?:boolean;codex_autorun?:boolean}>('/design/packaging-ai/status','GET',undefined,{timeoutMs:15000}).then(value=>{if(active&&current()){setConfigured(value.configured);setCodexAvailable(!!value.codex_available);setCodexAutorun(!!value.codex_autorun);if(!value.configured&&value.codex_available)setEngine('codex');setStatusError('');}}).catch(e=>{if(active&&current())setStatusError(e.message);});return()=>{active=false;};},[current,revision]);
 const run=codexRequest?.status==='waiting_for_codex'?codexRequest.run??null:null;
 const codexRunning=!!run&&(run.state==='queued'||run.state==='running');
 const codexId=codexRequest?.status==='waiting_for_codex'&&(codexRunning||!codexAutorun)?codexRequest.request_id:null;
 useEffect(()=>{if(!codexRunning)return;const timer=setInterval(()=>setNow(Date.now()),1000);return()=>clearInterval(timer);},[codexRunning]);
 useEffect(()=>{if(!codexId)return;let active=true;let timer:ReturnType<typeof setTimeout>|undefined;const controller=new AbortController();const check=async()=>{let waiting=true;try{const value=await api<CodexRequest>('/design/packaging-ai/codex/requests/'+codexId,'GET',undefined,{signal:controller.signal,timeoutMs:15000});if(active&&current()){setCodexRequest(value);setCodexError('');waiting=value.status==='waiting_for_codex'&&value.run?.state!=='failed';if(value.status==='completed'){setResult({projects:value.projects,reused:false});setHistoryOffset(0);setRevision(v=>v+1);notify(cardStudio?'Карточки готовы и сохранены':'Макеты готовы и сохранены');resultsSection.current?.scrollIntoView?.({behavior:'smooth',block:'start'});}}}catch(e){if(active&&current())setCodexError(e instanceof Error?e.message:'Не удалось проверить генерацию');}finally{if(active&&waiting)timer=setTimeout(()=>void check(),4000);}};timer=setTimeout(()=>void check(),4000);return()=>{active=false;if(timer)clearTimeout(timer);controller.abort();};},[codexId,current,notify,cardStudio]);
 const skuId=sku?.id;
 useEffect(()=>{let active=true;if(!skuId)return;const params=new URLSearchParams({sku_id:skuId,limit:'12'});if(cursor)params.set('cursor',cursor);
  api<Page>('/design/assets-page?'+params,'GET',undefined,{timeoutMs:15000}).then(value=>{if(active&&current()){setPage(value);setLibraryError('');}}).catch(e=>{if(active&&current())setLibraryError(e.message);});return()=>{active=false;};
 },[skuId,cursor,revision,current]);
 useEffect(()=>{let active=true;if(!skuId)return;const params=new URLSearchParams({sku_id:skuId,limit:'6',offset:String(historyOffset),kind:cardStudio?'product_card':'packaging'});
  api<History>('/design/packaging-ai/history?'+params,'GET',undefined,{timeoutMs:15000}).then(value=>{if(active&&current()){setHistory(value);setHistoryError('');}}).catch(e=>{if(active&&current())setHistoryError(e.message);});return()=>{active=false;};
 },[skuId,historyOffset,revision,current,cardStudio]);
 // Restore the latest unfinished generation of this product after a reload.
 useEffect(()=>{if(!skuId||!codexAvailable)return;let active=true;const controller=new AbortController();api<{items:CodexRequest[]}>('/design/packaging-ai/codex/requests?sku_id='+encodeURIComponent(skuId),'GET',undefined,{signal:controller.signal,timeoutMs:15000}).then(value=>{if(active&&current()){const items=value.items.filter(row=>cardStudio?row.deliverable==='product_card':row.deliverable!=='product_card');setCodexError('');setCodexRequest(previous=>previous?items.find(row=>row.request_id===previous.request_id)??previous:items.find(row=>row.status==='waiting_for_codex')??null);}}).catch(e=>{if(active&&current())setCodexError(e instanceof Error?e.message:'Не удалось восстановить генерацию');});return()=>{active=false;controller.abort();};},[skuId,codexAvailable,current,cardStudio]);
 function changed(){requestId.current=null;}
 function selectFile(value:File|null){if(value&&(!['image/png','image/jpeg','image/webp'].includes(value.type)||value.size>8*1024*1024)){setFile(null);setFilePreview('');setFileError('Выберите PNG, JPEG или WebP до 8 МБ');return;}setFileError('');setFile(value);setFilePreview(value?URL.createObjectURL(value):'');}
 function choose(value:CatalogOption|null){if(!current()||pending.current)return;selectionVersion.current++;const location=new URL(window.location.href);if(value)location.searchParams.set('designSku',value.id);else location.searchParams.delete('designSku');window.history.replaceState(null,'',location.pathname+location.search+location.hash);changed();const same=sku?.id===value?.id;setSku(value);setPickerOpen(!value);if(same)return;setPreviewProject(null);setCodexRequest(null);setCodexError('');setSelected([]);setPage(null);setCursor(null);setPrevious([]);setResult(null);setHistory(null);setHistoryOffset(0);setHistoryError('');setMode('create');setError('');setLibraryError('');setCustomPrompt(null);selectFile(null);if(fileInput.current)fileInput.current.value='';}
 function toggle(asset:Asset){if(!current()||pending.current)return;changed();setSelected(old=>old.some(a=>a.id===asset.id)?old.filter(a=>a.id!==asset.id):old.length<3?[...old,asset]:old);}
 async function upload(){if(!sku||!file||!writable||!current()||pending.current)return;pending.current=true;setElapsed(0);setBusy(true);setError('');setOperation('upload');setProgress('Загружаем изображение…');
  try{const png=await toPNG(file);if(!current())return;const asset=await api<{id:string;width:number;height:number}>('/design/assets','POST',{sku_id:sku.id,name:file.name.slice(0,190)||'Фото товара',rights:rights.trim(),png},{timeoutMs:60000});if(!current())return;
   changed();setSelected(old=>old.length<3?[...old,{...asset,name:file.name,image_url:'/api/design/assets/'+asset.id+'/image'}]:old);setRevision(v=>v+1);setCursor(null);setPrevious([]);setPage(null);selectFile(null);if(fileInput.current)fileInput.current.value='';notify(selected.length<3?'Изображение сохранено и выбрано':'Изображение сохранено в библиотеку. Чтобы выбрать его, уберите одно из трёх выбранных.');
  }catch(e){if(current())setError(e instanceof Error?e.message:'Не удалось загрузить изображение');}finally{pending.current=false;if(current()){setBusy(false);setOperation(null);setProgress('');}}
 }
 const refinementReady=mode==='create'||(selected.length>0&&instructions.trim().length>0);
 const dimensionsReady=Number.isInteger(widthMm)&&widthMm>=40&&widthMm<=400&&Number.isInteger(heightMm)&&heightMm>=40&&heightMm<=500;
 const engineReady=engine==='codex'?codexAvailable:!!configured;
 const archived=sku?.status==='archived';
 const ready=!!sku&&!archived&&refinementReady&&dimensionsReady;
 const projects=[...(historyOffset===0&&codexRequest?.status==='completed'?codexRequest.projects:[]),...(historyOffset===0?result?.projects??[]:[]),...history?.items??[]].filter((project,index,all)=>all.findIndex(p=>p.id===project.id)===index);
 function parameters(){return {sku_id:sku!.id,sku_version:sku!.version,source_asset_ids:selected.map(a=>a.id),mode,packaging,style,audience,palette,material,preserve,instructions,variants,deliverable,width_mm:widthMm,height_mm:heightMm,front_text:frontText,...(cardStudio?{card_kind:cardKind}:{})};}
 const briefKey=ready?JSON.stringify(parameters()):'';
 // The prompt follows the settings; a manual edit is kept until the user restores the generated one.
 useEffect(()=>{if(!briefKey)return;let active=true;const controller=new AbortController();const timer=setTimeout(()=>{setBriefLoading(true);api<Brief>('/design/packaging-ai/brief','POST',JSON.parse(briefKey),{signal:controller.signal,timeoutMs:30000}).then(value=>{if(active&&current()){setBrief({...value,key:briefKey});setBriefError('');}}).catch(e=>{if(active&&current())setBriefError(e instanceof Error?e.message:'Не удалось собрать промт');}).finally(()=>{if(active&&current())setBriefLoading(false);});},400);return()=>{active=false;clearTimeout(timer);controller.abort();};},[briefKey,current]);
 const generatedPrompt=brief&&brief.key===briefKey?brief.prompt.trimEnd():'';
 const promptValue=customPrompt??generatedPrompt;
 const promptEdited=customPrompt!==null&&customPrompt.trim()!==generatedPrompt;
 const promptStale=promptEdited&&!!generatedPrompt&&editedFor!==briefKey;
 const promptReady=promptValue.trim().length>0;
 function editPrompt(value:string){changed();setCustomPrompt(value);setEditedFor(briefKey);}
 function resetPrompt(){changed();setCustomPrompt(null);}
 function downloadPrompt(){if(!promptReady||!current())return;const url=URL.createObjectURL(new Blob([promptValue],{type:'text/plain;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download=(sku?.code||'product')+'-prompt.txt';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 async function copyCommand(){if(!codexRequest||!current())return;const command='Обработай заявку '+codexRequest.request_id;try{if(navigator.clipboard&&window.isSecureContext)await navigator.clipboard.writeText(command);else{const element=document.createElement('textarea');element.value=command;element.setAttribute('readonly','');element.style.position='fixed';element.style.opacity='0';document.body.appendChild(element);try{element.select();if(!document.execCommand('copy'))throw Error('Clipboard unavailable');}finally{element.remove();}}if(current())setCopied(true);}catch{if(current())setCodexError('Не удалось скопировать. Выделите команду вручную.');}}
 function refine(project:Project){if(!current()||pending.current||!writable)return;changed();if(cardStudio&&project.card_kind)setCardKind(project.card_kind);setPreviewProject(null);setSelected([{id:project.result_asset_id,name:project.title,image_url:project.image_url,width:1200,height:1500}]);setMode('refine');setInstructions('');setCustomPrompt(null);setError('');setupSection.current?.scrollIntoView?.({behavior:'smooth',block:'start'});}
 async function restart(){if(!codexRequest||!writable||!current()||pending.current)return;pending.current=true;setOperation('run');setCodexError('');
  try{const value=await api<CodexRequest>('/design/packaging-ai/codex/requests/'+codexRequest.request_id+'/run','POST',{},{timeoutMs:30000});if(current())setCodexRequest(value);}catch(e){if(current())setCodexError(e instanceof Error?e.message:'Не удалось запустить генерацию');}finally{pending.current=false;if(current())setOperation(null);}}
 async function generate(){if(!ready||!promptReady||!engineReady||!writable||codexRunning||!current()||pending.current)return;pending.current=true;setElapsed(0);setBusy(true);setCopied(false);setError('');setCodexError('');setOperation('generate');setProgress(engine==='codex'?'Запускаем генерацию…':'ИИ создаёт изображения. Обычно это 1–3 минуты…');
  const body={...parameters(),custom_prompt:promptEdited?customPrompt!.trim():''};
  try{requestId.current??=crypto.randomUUID();if(engine==='codex'){const value=await api<CodexRequest>('/design/packaging-ai/codex/requests','POST',{request_id:requestId.current,...body},{timeoutMs:30000});if(current()){requestId.current=null;setCodexRequest(value);if(value.status==='completed'){setResult({projects:value.projects,reused:true});setRevision(v=>v+1);}}}else{const value=await api<Result>('/design/packaging-ai/generate','POST',{request_id:requestId.current,...body},{timeoutMs:210000});if(current()){requestId.current=null;setResult(value);setHistoryOffset(0);setRevision(v=>v+1);notify(cardStudio?'Карточки товара сохранены':'Варианты упаковки сохранены в проектах дизайнера');}}}
  catch(e){if(current())setError(e instanceof Error?e.message:'Не удалось создать изображение');}finally{pending.current=false;if(current()){setBusy(false);setOperation(null);setProgress('');}}
 }
 const generating=operation==='generate'||codexRunning;
 const pendingCount=codexRunning?codexRequest?.input?.variants??variants:operation==='generate'&&engine==='api'?variants:0;
 const runSeconds=run?.started_at?Math.max(0,Math.floor(now/1000-run.started_at)):0;
 const missing=!sku?'Выберите товар':archived?'Товар в архиве — выберите активный':mode==='refine'&&!selected.length?'Выберите изображение-основу для изменения':mode==='refine'&&!instructions.trim()?'Опишите, что изменить':!dimensionsReady?'Ширина 40–400 мм, высота 40–500 мм':!promptReady?(briefLoading?'Собираем промт…':'Промт пуст'):!engineReady&&configured!==null?'Генерация не подключена — промт можно скачать':'';
 const kindLabel=cardStudio?cardKinds.find(k=>k.key===cardKind)?.title:deliverable==='mockup'?'Объёмная упаковка':'Плоская лицевая сторона';
 const actionLabel=codexRunning?'Идёт генерация…':operation==='generate'?'Запускаем…':'Сгенерировать '+variants+' '+variantWord(variants);
 return <div className={styles.workspace}>
  <div className={styles.intro}><p>{cardStudio?'Выберите товар и фото, задайте формат — промт соберётся сам. Проверьте или поправьте его и нажмите «Сгенерировать».':'Выберите товар и образцы, задайте вид упаковки — промт соберётся сам. Проверьте его и нажмите «Сгенерировать».'}</p><div className={styles.links}><Link href={sku?scopedHref('/products/editor',sku.id,new URLSearchParams(window.location.search)):'/products/editor'}>Редактор фото</Link><Link href={sku?scopedHref(cardStudio?'/products/design':'/products/cards',sku.id,new URLSearchParams(window.location.search)):cardStudio?'/products/design':'/products/cards'}>{cardStudio?'Дизайн упаковки':'ИИ-карточки товара'}</Link><Link href={sku?scopedHref('/products/designer',sku.id,new URLSearchParams(window.location.search)):'/products/designer'}>Студия и согласование</Link></div></div>
  {statusError&&<p className="fat-error-state" role="alert">Не удалось проверить генератор: {statusError}</p>}
  {!writable&&<p className="fat-notice">Можно просматривать и скачивать результаты. Для генерации нужны права дизайнера или продакт-менеджера.</p>}
  <div className={styles.workbench}>
   <div className={styles.main}>
    <section className="fat-panel" aria-labelledby="ai-product" data-help-anchor>
     <div className={styles.sectionHead}><HelpHeading as="h2" help={{id:'packaging-a-i-workspace.638867d5'}} id="ai-product"><span className={styles.num} data-ready={!!sku}>{sku?<Check size={14} aria-hidden="true"/>:'1'}</span>Товар</HelpHeading>{sku&&<Button variant="ghost" size="small" disabled={busy} onClick={()=>setPickerOpen(value=>!value)}>{pickerOpen?'Свернуть':'Сменить товар'}</Button>}</div>
     {sku&&<div className={styles.product}><div><strong>{sku.name}</strong><small>{sku.code} · версия {sku.version}</small></div></div>}
     {archived&&<p className={styles.warning}>Товар в архиве — для него нельзя создать карточку или макет. Выберите активный товар.</p>}
     <div hidden={!pickerOpen&&!!sku}><PagedCatalogPicker label={cardStudio?'Товар для карточки':'Товар для нового дизайна'} user={user} value={sku} onChange={choose} disabled={busy||!writable}/></div>
    </section>
    <section className="fat-panel" aria-labelledby="ai-references">
     <div className={styles.sectionHead}><h2 id="ai-references"><span className={styles.num} data-ready={selected.length>0}>{selected.length?<Check size={14} aria-hidden="true"/>:'2'}</span>{cardStudio?'Фото товара':'Образцы'}</h2><span className={styles.count}>{selected.length} из 3</span></div>
     <p className={styles.hint}>{cardStudio?'Первое изображение — основа: товар и упаковка будут сохранены. Ещё два можно добавить как референсы стиля. Без фото получится концепция.':'Основной образец задаёт форму и композицию, дополнительные — цвета и настроение. Можно продолжить без образцов.'}</p>
     <div className={styles.referenceCards}>
      {selected.map((asset,index)=><article key={asset.id}>{asset.image_url&&<Image unoptimized src={asset.image_url} width={160} height={180} alt={asset.name}/>}<strong>{index===0?'Основа':'Референс'}</strong><span>{asset.name}</span><div className={styles.cardButtons}>{index>0&&<Button variant="secondary" size="small" disabled={busy||!writable} onClick={()=>{changed();setSelected(old=>[asset,...old.filter(a=>a.id!==asset.id)]);}}>Сделать основным</Button>}<Button variant="ghost" size="small" aria-label={'Убрать '+asset.name} disabled={busy||!writable} onClick={()=>toggle(asset)}>Убрать</Button></div></article>)}
      {selected.length<3&&<label className={styles.addTile} data-disabled={busy||!sku||!writable}><ImagePlus size={22} aria-hidden="true"/><strong>Загрузить фото</strong><small>PNG, JPG или WebP до 8 МБ</small><input ref={fileInput} className="fat-sr" type="file" accept="image/png,image/jpeg,image/webp" disabled={busy||!sku||!writable} onChange={e=>selectFile(e.target.files?.[0]??null)}/></label>}
     </div>
     {file&&filePreview&&<div className={styles.upload}><Image unoptimized src={filePreview} width={120} height={120} alt="Предпросмотр загружаемого изображения"/><div className={styles.fields}><p>{file.name} · {(file.size/1024/1024).toFixed(1)} МБ</p><label>Права на использование<input value={rights} maxLength={2000} onChange={e=>setRights(e.target.value)}/></label><div className={styles.links}><Button variant="secondary" disabled={busy||rights.trim().length<3} aria-busy={operation==='upload'} onClick={()=>void upload()}>{operation==='upload'?<><LoaderCircle className={styles.spinner} size={16} aria-hidden="true"/>Сохраняем…</>:'Сохранить и выбрать'}</Button><Button variant="ghost" disabled={busy} onClick={()=>{selectFile(null);if(fileInput.current)fileInput.current.value='';}}>Отмена</Button></div></div></div>}
     {fileError&&<p className="fat-error-state" role="alert">{fileError}</p>}
     {!sku&&<p className={styles.hint}>Сначала выберите товар — фото сохранится в его библиотеке.</p>}
     {sku&&<details className={styles.drawer} open={libraryOpen} onToggle={e=>setLibraryOpen((e.target as HTMLDetailsElement).open)}><summary>Выбрать из библиотеки товара{page?' · '+page.items.length+(page.has_more?'+':''):''}</summary>{libraryError&&<p role="alert">{libraryError}</p>}{!page&&!libraryError&&<p role="status">Загружаем библиотеку…</p>}
      <div className={styles.gallery}>{page?.items.map(asset=><button className="fat-control" type="button" key={asset.id} disabled={busy||!writable||(!selected.some(a=>a.id===asset.id)&&selected.length===3)} aria-label={asset.name} aria-pressed={selected.some(a=>a.id===asset.id)} onClick={()=>toggle(asset)}>{asset.image_url&&<Image unoptimized src={asset.image_url} width={160} height={180} alt=""/>}<span>{asset.name}</span><small>{selected.some(a=>a.id===asset.id)?'✓ Выбрано':'Выбрать'}</small></button>)}</div>
      {page?.items.length===0&&<p className={styles.hint}>Библиотека пуста. Загрузите фото выше.</p>}
      {(previous.length>0||page?.has_more)&&<div className={styles.links}><Button variant="secondary" size="small" disabled={busy||!previous.length} onClick={()=>{setPage(null);setCursor(previous.at(-1)??null);setPrevious(old=>old.slice(0,-1));}}>Назад</Button><Button variant="secondary" size="small" disabled={busy||!page?.has_more} onClick={()=>{if(page?.next_cursor){setPrevious(old=>[...old,cursor]);setCursor(page.next_cursor);setPage(null);}}}>Далее</Button></div>}
     </details>}
    </section>
    <section ref={setupSection} className="fat-panel" aria-labelledby="ai-format">
     <h2 id="ai-format"><span className={styles.num} data-ready={ready}>3</span>{cardStudio?'Какую карточку создаём':'Какой макет нужен'}</h2>
     <fieldset disabled={busy||!writable} className={styles.fields}>
      <div className={styles.segmented} role="radiogroup" aria-label="Режим работы">{(['create','refine'] as const).map(value=><button type="button" role="radio" key={value} aria-checked={mode===value} onClick={()=>{changed();setMode(value);}}>{value==='create'?(cardStudio?'Новая':'Создать новый'):(cardStudio?'Изменить':'Доработать образец')}</button>)}</div>
      {mode==='refine'&&<p className={styles.hint}>Сохраним основу выбранного изображения и изменим только то, что вы опишете. Прежний вариант останется в истории.</p>}
      {cardStudio?<div className={styles.choices} role="group" aria-label="Формат карточки">{cardKinds.map(item=><button type="button" className="fat-control" key={item.key} aria-pressed={cardKind===item.key} onClick={()=>{changed();setCardKind(item.key);}}><strong>{item.title}</strong><span>{item.note}</span></button>)}</div>:<><div className={styles.choices} role="group" aria-label="Вид результата">
       <button className="fat-control" type="button" aria-pressed={deliverable==='mockup'} onClick={()=>{changed();setDeliverable('mockup');}}><strong>Объёмная упаковка</strong><span>Как товар выглядит на полке</span></button>
       <button className="fat-control" type="button" aria-pressed={deliverable==='artwork'} onClick={()=>{changed();setDeliverable('artwork');}}><strong>Плоская лицевая сторона</strong><span>Оформление одной стороны без ракурса</span></button>
      </div>
      <div className={styles.options}>
       <label>Тип упаковки<select disabled={mode==='refine'} value={packaging} onChange={e=>{changed();setPackaging(e.target.value);}}>{mode==='refine'?<option value={packaging}>Как в образце</option>:Object.entries(packNames).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
       <label>Ширина, мм<input aria-label="Ширина макета, мм" type="number" min={40} max={400} value={Number.isNaN(widthMm)?'':widthMm} onChange={e=>{changed();setWidthMm(e.target.valueAsNumber);}}/></label>
       <label>Высота, мм<input aria-label="Высота макета, мм" type="number" min={40} max={500} value={Number.isNaN(heightMm)?'':heightMm} onChange={e=>{changed();setHeightMm(e.target.valueAsNumber);}}/></label>
      </div></>}
      <div className={styles.options}><label>Стиль<select disabled={mode==='refine'} value={style} onChange={e=>{changed();setStyle(e.target.value);}}>{mode==='refine'?<option value={style}>Как в основе</option>:Object.entries(styleNames).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
       <Select label="Варианты" value={variants} onChange={e=>{changed();setVariants(Number(e.target.value));}}>{[1,2,3].map(n=><option key={n} value={n}>{n}</option>)}</Select>
      </div>
      <label>{cardStudio?'Что создать или изменить':'Пожелания к дизайну'}<textarea value={instructions} maxLength={1600} rows={3} placeholder={mode==='refine'?'Например: сделать фон светлее, увеличить название':'Например: крупное название, минимум декора, акцент на вкусе'} onChange={e=>{changed();setInstructions(e.target.value);}}/></label>
      <label>{cardStudio?'Надписи на карточке':'Текст на лицевой стороне'}<textarea aria-label={cardStudio?'Надписи на карточке':'Текст на лицевой стороне'} value={frontText} maxLength={300} rows={2} placeholder="Короткие подписи. Название и бренд берутся из карточки товара." onChange={e=>{changed();setFrontText(e.target.value);}}/></label>
      <details className={styles.drawer}><summary>Аудитория, палитра и что сохранить</summary><div className={styles.fields}>
       <div className={styles.options}><label>Для кого продукт<input value={audience} maxLength={160} placeholder="Любители здорового завтрака" onChange={e=>{changed();setAudience(e.target.value);}}/></label><label>Цветовая палитра<input value={palette} maxLength={120} placeholder="Молочный, зелёный, золотой" onChange={e=>{changed();setPalette(e.target.value);}}/></label>{!cardStudio&&<label>Материал упаковки<input value={material} maxLength={80} placeholder="Матовый крафт" onChange={e=>{changed();setMaterial(e.target.value);}}/></label>}</div>
       <div className={styles.presets} aria-label="Примеры палитры">{['Молочный и зелёный','Белый и чёрный','Крафт и терракотовый'].map(value=><button className="fat-control" type="button" key={value} onClick={()=>{changed();setPalette(value);}}>{value}</button>)}</div>
       <label>Что обязательно сохранить<input value={preserve} maxLength={240} placeholder="Логотип, расположение названия" onChange={e=>{changed();setPreserve(e.target.value);}}/></label>
      </div></details>
     </fieldset>
    </section>
   </div>
   <aside className={styles.summary} aria-label="Промт и запуск">
    <div className={styles.sectionHead}><HelpHeading as="h2" help={{id:'packaging-a-i-workspace.00f0203b'}}><span className={styles.num} data-ready={promptReady}>4</span>Промт</HelpHeading>{ready&&<span className={styles.tag} data-edited={promptEdited}>{briefLoading&&!promptEdited?'обновляется…':promptEdited?'изменён вручную':'собран автоматически'}</span>}</div>
    {!ready&&<p className={styles.hint}>{missing}. Промт соберётся из товара и настроек.</p>}
    {ready&&<>
     <textarea className={styles.prompt} aria-label="Промт для генерации" value={promptValue} maxLength={3000} rows={14} disabled={busy||!writable} placeholder={briefLoading?'Собираем промт…':''} onChange={e=>editPrompt(e.target.value)}/>
     {promptStale&&<p className={styles.warning}>Настройки изменились, а промт отредактирован вручную и не обновлён.</p>}
     <div className={styles.links}>{promptEdited&&<Button variant="ghost" size="small" disabled={busy} onClick={resetPrompt}><RotateCcw size={14} aria-hidden="true"/>{promptStale?'Собрать заново':'Вернуть автоматический'}</Button>}<Button variant="ghost" size="small" disabled={!promptReady} onClick={downloadPrompt}><Download size={14} aria-hidden="true"/>Скачать</Button></div>
     {briefError&&<p className="fat-error-state" role="alert">{briefError}</p>}
     {brief?.warnings.map(warning=><p key={warning} className={styles.warning}>{warning}</p>)}
    </>}
    <dl className={styles.facts}><dt>Результат<ContextHelp help={{id:'packaging-a-i-workspace.9fa227c5'}}/></dt><dd>{kindLabel} · {cardStudio?'1200 × 1500 px':dimensionsReady?widthMm+' × '+heightMm+' мм':'—'}</dd><dt>Генератор<ContextHelp help={{id:'packaging-a-i-workspace.09638575'}}/></dt><dd>{codexAvailable&&configured?<select aria-label="Способ генерации" value={engine} onChange={e=>{changed();setEngine(e.target.value as 'api'|'codex');}}><option value="api">OpenAI API</option><option value="codex">Codex</option></select>:engine==='codex'?(codexAutorun?'Создаётся автоматически':'Codex · вручную в чате'):configured?'OpenAI API':'не подключён'}</dd></dl>
    <Button className={styles.aiAction} disabled={busy||generating||!ready||!promptReady||!engineReady||!writable} aria-busy={generating} onClick={()=>void generate()}>{generating?<LoaderCircle className={styles.spinner} size={17} aria-hidden="true"/>:<Sparkles size={17} aria-hidden="true"/>}{actionLabel}</Button>
    {missing&&ready&&<p className={styles.hint}>{missing}</p>}
    {progress&&<p role="status" className={styles.hint}>{progress} · {clock(elapsed)}</p>}
    {codexRunning&&<p role="status" className={styles.hint}>{run?.state==='queued'?'В очереди: ждём окончания предыдущей генерации…':'Codex рисует изображения · '+clock(runSeconds)+'. Обычно около минуты на вариант — можно уйти со страницы, результат сохранится.'}</p>}
    {run?.state==='failed'&&<div className="fat-error-state" role="alert"><p>{run.error||'Генерация не удалась.'}</p><Button variant="secondary" size="small" disabled={operation==='run'||!writable} onClick={()=>void restart()}><RotateCcw size={14} aria-hidden="true"/>Повторить</Button></div>}
    {codexRequest?.status==='waiting_for_codex'&&!run&&codexAutorun&&<div className={styles.hint}><p>Есть незапущенная генерация для этого товара.</p><Button variant="secondary" size="small" disabled={operation==='run'||!writable} onClick={()=>void restart()}>Запустить</Button></div>}
    {codexRequest?.status==='waiting_for_codex'&&!run&&!codexAutorun&&<div className={styles.hint}><p>Автозапуск не настроен. Отправьте команду в чат Codex — результат появится здесь.</p><code tabIndex={0}>Обработай заявку {codexRequest.request_id}</code><Button variant="secondary" size="small" onClick={()=>void copyCommand()}><Copy size={14} aria-hidden="true"/>{copied?'Скопировано':'Скопировать команду'}</Button></div>}
    {codexRequest?.status==='needs_update'&&<p className={styles.warning}>Товар изменился после запуска. Сгенерируйте заново с актуальными данными.</p>}
    {error&&<p className="fat-error-state" role="alert">{error}</p>}{codexError&&<p className="fat-error-state" role="alert">{codexError}</p>}
    <small className={styles.hint}>{cardStudio?'Каждый результат — новая версия. Проверьте надписи и соответствие товару перед размещением.':'PNG — концепция для согласования, не печатный оригинал-макет.'}</small>
   </aside>
  </div>
  <section ref={resultsSection} className="fat-panel" aria-labelledby="ai-results">
   <div className={styles.sectionHead}><h2 id="ai-results">{cardStudio?'Карточки товара':'Макеты'}</h2>{sku&&<Button variant="ghost" size="small" disabled={busy} onClick={()=>setRevision(v=>v+1)}>Обновить</Button>}</div>
   {!sku&&<p className={styles.hint}>Выберите товар — здесь появятся его сохранённые и новые варианты.</p>}
   {sku&&<>{historyError&&<p role="alert">Не удалось загрузить варианты: {historyError}</p>}{!history&&!historyError&&<p role="status">Загружаем варианты…</p>}
    <div className={styles.results}>
     {historyOffset===0&&Array.from({length:pendingCount},(_,index)=><article key={'pending'+index} className={styles.pendingCard} aria-busy="true"><div><LoaderCircle className={styles.spinner} size={26} aria-hidden="true"/><span>Генерируем вариант {index+1}…</span></div></article>)}
     {projects.map((project,index)=><article key={project.id}><button type="button" className={styles.previewButton} aria-label={'Рассмотреть макет: '+project.title} onClick={()=>setPreviewProject(project)}><Image unoptimized src={project.image_url} width={400} height={500} alt={project.title}/></button><span className={styles.eyebrow}>Вариант {index+1+historyOffset} · {project.status==='approved'?'утверждён':project.status==='review'?'на согласовании':project.status==='rejected'?'на доработке':'черновик'}</span><h3>{project.title}</h3><div className={styles.resultActions}><Button className={styles.aiSecondary} variant="secondary" size="small" disabled={busy||!writable||!project.result_asset_id} onClick={()=>refine(project)}><Sparkles size={14} aria-hidden="true"/>Доработать этот вариант</Button><a className="fat-button fat-button-secondary fat-button-small" href={project.image_url} target="_blank" rel="noreferrer">Открыть PNG</a><a className="fat-button fat-button-ghost fat-button-small" href={'/api/design/packaging-ai/projects/'+encodeURIComponent(project.id)+'/package'}>Скачать ZIP</a><Link className="fat-button fat-button-ghost fat-button-small" href={scopedHref('/products/editor',sku?.id??'',new URLSearchParams(window.location.search))+'&asset='+encodeURIComponent(project.result_asset_id)}>В редакторе фото</Link></div></article>)}
    </div>
    {history?.items.length===0&&!result&&!pendingCount&&<p className={styles.hint}>Пока нет вариантов. Настройте параметры и нажмите «Сгенерировать».</p>}
    {(historyOffset>0||history?.has_more)&&<div className={styles.links}><Button variant="secondary" size="small" disabled={busy||historyOffset===0} onClick={()=>{setHistory(null);setHistoryError('');setHistoryOffset(old=>Math.max(0,old-6));}}>Предыдущие варианты</Button><Button variant="secondary" size="small" disabled={busy||!history?.has_more} onClick={()=>{if(history?.next_offset!=null){setHistoryOffset(history.next_offset);setHistory(null);setHistoryError('');}}}>Следующие варианты</Button></div>}
   </>}
  </section>
  <Dialog open={!!previewProject} onOpenChange={open=>{if(!open)setPreviewProject(null);}} title="Просмотр макета">{previewProject&&<div className={styles.largePreview}><Image unoptimized src={previewProject.image_url} width={1200} height={1500} alt={previewProject.title}/><p>{previewProject.title}</p><div className={styles.links}><a className="fat-button fat-button-secondary" href={'/api/design/packaging-ai/projects/'+encodeURIComponent(previewProject.id)+'/package'}>Скачать пакет макета</a><Button className={styles.aiSecondary} variant="secondary" disabled={busy||!writable} onClick={()=>refine(previewProject)}><Sparkles size={15} aria-hidden="true"/>Доработать этот вариант</Button></div></div>}</Dialog>
 </div>;
}

async function toPNG(file:File){
 if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>8*1024*1024)throw Error('Выберите PNG, JPEG или WebP до 8 МБ');
 const image=await createImageBitmap(file);
 try{const scale=Math.min(1,1600/image.width,1600/image.height);const canvas=document.createElement('canvas');canvas.width=Math.max(32,Math.round(image.width*scale));canvas.height=Math.max(32,Math.round(image.height*scale));const context=canvas.getContext('2d');if(!context)throw Error('Браузер не поддерживает обработку изображения');context.fillStyle='#FFFFFF';context.fillRect(0,0,canvas.width,canvas.height);context.drawImage(image,0,0,canvas.width,canvas.height);return canvas.toDataURL('image/png');}finally{image.close();}
}
