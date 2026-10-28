'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {date,type User} from '../lib/types';
import {BrowserEANScanner} from './BrowserEANScanner';
import {HelpHeading} from '../ui/ContextHelp';
import {Button} from '../ui';

type Context={receipt_id:string;receipt_version:number;sku_version:number;sku_name:string;registered_ean:string;lot:string;received:number;defective:number;remaining:number;expires_on:string};
type Evidence={id:string;attachment_id:string|null;note:string;created_at:string;snapshot:Context&{barcode:string|null;barcode_verified:boolean}};
type Data={context:Context;items:Evidence[];photos:{id:string;file_name:string}[];can_record:boolean};
type Preview={matched:boolean;state:string;receipt_version:number;sku_version:number};
type Photo={file_name:string;mime_type:string;content_base64:string};
type Payload=Partial<Photo>&{receipt_version:number;sku_version:number;idempotency_key:string;note:string;barcode?:string};
type Props={user:User;receiptId:string;receiptVersion?:number;notify:(message:string)=>void};
const message=(error:unknown)=>error instanceof Error?error.message:'Не удалось выполнить запрос';
export function ReceiptEvidenceWorkspace(props:Props){
 const [identity,setIdentity]=useState({user:props.user,generation:0});if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <Session key={identity.generation+'|'+JSON.stringify([props.user.roles,props.user.permissions])+'|'+props.receiptId+'|'+props.receiptVersion} {...props}/>;
}
function Session({user,receiptId,notify}:Props){
 const allowed=user.permissions.includes('procurement.read'),writer=user.permissions.includes('procurement.write');
 const endpoint='/receipt-evidence/'+encodeURIComponent(receiptId),alive=useRef(true),sequence=useRef(0),fileSequence=useRef(0),photoInput=useRef<HTMLInputElement>(null);
 const [data,setData]=useState<Data|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[reading,setReading]=useState(false),[barcode,setBarcode]=useState(''),[note,setNote]=useState(''),[photo,setPhoto]=useState<Photo|null>(null),[preview,setPreview]=useState<Preview|null>(null),[pending,setPending]=useState<Payload|null>(null),[saved,setSaved]=useState<Evidence|null>(null),[camera,setCamera]=useState<{key:string;active:boolean}|null>(null);
 const cameraKey=receiptId+'|'+data?.context.receipt_version+'|'+data?.context.sku_version;const cameraActive=camera?.key===cameraKey&&camera.active;
 const cameraActivity=useCallback((active:boolean)=>setCamera({key:cameraKey,active}),[cameraKey]);
 const acceptCameraCode=useCallback((code:string)=>{sequence.current++;setBusy(false);setBarcode(code);setPreview(null);setError('');},[]);
 useEffect(()=>{alive.current=true;let current=true;const requests=sequence,files=fileSequence;const request=++requests.current;
  if(allowed)api<Data>(endpoint).then(result=>{if(current&&request===sequence.current)setData(result);}).catch(e=>{if(current&&request===sequence.current)setError(message(e));});
  return()=>{current=false;alive.current=false;requests.current++;files.current++;};
 },[allowed,endpoint]);
 async function refresh(){if(busy||cameraActive)return;const request=++sequence.current;setBusy(true);setError('');
  try{const result=await api<Data>(endpoint);if(alive.current&&request===sequence.current){setData(result);setPending(null);setPreview(null);setSaved(null);}}
  catch(e){if(alive.current&&request===sequence.current)setError(message(e));}finally{if(alive.current&&request===sequence.current)setBusy(false);}
 }
 async function check(){if(!data||busy||cameraActive)return;const request=++sequence.current;setBusy(true);setError('');setPreview(null);
  try{const result=await api<Preview>(endpoint+'/barcode-preview','POST',{barcode});if(alive.current&&request===sequence.current){setPreview(result);if(!result.matched)setError('EAN-13 не подтверждён: проверьте цифры и зарегистрированный товар.');}}
  catch(e){if(alive.current&&request===sequence.current)setError(message(e));}finally{if(alive.current&&request===sequence.current)setBusy(false);}
 }
 async function choose(file:File|undefined){const request=++fileSequence.current;setPhoto(null);setReading(false);setError('');if(!file)return;
  if(!['image/png','image/jpeg'].includes(file.type)||file.size>5*1024*1024||file.size===0){setError('Выберите PNG/JPEG размером до 5 МиБ.');if(photoInput.current)photoInput.current.value='';return;}
  setReading(true);const reader=new FileReader();reader.onload=()=>{if(alive.current&&request===fileSequence.current&&typeof reader.result==='string'){setReading(false);setPhoto({file_name:file.name,mime_type:file.type,content_base64:reader.result.split(',')[1]});}};
  reader.onerror=()=>{if(alive.current&&request===fileSequence.current){setReading(false);setError('Не удалось прочитать фото.');}};reader.readAsDataURL(file);
 }
 async function save(){if(!data||busy||reading||cameraActive||!writer||!data.can_record)return;let payload=pending;
  if(!payload){if(note.trim().length<3||(!barcode&&!photo)){setError('Укажите основание и фото или EAN-13.');return;}
   if(barcode&&(!preview?.matched||preview.receipt_version!==data.context.receipt_version||preview.sku_version!==data.context.sku_version)){setError('Проверьте EAN-13 на текущей версии акта перед сохранением.');return;}
   payload={receipt_version:data.context.receipt_version,sku_version:data.context.sku_version,idempotency_key:crypto.randomUUID(),note,...(barcode?{barcode}:{}),...photo};setPending(payload);
  }
  const request=++sequence.current;setBusy(true);setError('');
  try{const result=await api<{evidence:Evidence;replayed:boolean}>(endpoint+'/record','POST',payload);if(alive.current&&request===sequence.current){setSaved(result.evidence);setPending(null);setPreview(null);setBarcode('');setPhoto(null);if(photoInput.current)photoInput.current.value='';setNote('');notify(result.replayed?'Повтор подтверждён: исходное доказательство сохранено':'Доказательство акта сохранено');setData(null);try{const current=await api<Data>(endpoint);if(alive.current&&request===sequence.current)setData(current);}catch(e){if(alive.current&&request===sequence.current)setError('Доказательство сохранено; текущий акт не обновлён: '+message(e));}}}
  catch(e){if(alive.current&&request===sequence.current)setError(message(e));}finally{if(alive.current&&request===sequence.current)setBusy(false);}
 }
 if(!allowed)return <p>Нет доступа к доказательствам приёмки.</p>;
 const canWrite=writer&&data?.can_record;
 return <section className="panel receipt-evidence-workspace" aria-label="Доказательства акта приёмки" data-help-anchor><HelpHeading as="h3" help={{id:'receipt-evidence-workspace.a8d102a1'}}>Фото и EAN-13 акта приёмки</HelpHeading><p className="panel-note">Фото и введённый код проверяются вручную. Проверка сверяет контрольную цифру EAN-13 и сохранённый артикул. Камера может локально считать EAN-13 в поддерживаемом браузере; сервер отдельно сверяет код с артикулом. DataMatrix и внешняя проверка не подключены. Остатки не изменяются.</p>
 <button type="button" className="fat-button fat-button-secondary secondary" disabled={busy||cameraActive} onClick={refresh}>Обновить исходные данные</button>{error&&<p role="alert" className="error">{error}</p>}
 {saved&&<p role="status">Сохранён снимок версии {saved.snapshot.receipt_version}.</p>}
 {data&&<><p>Товар: {data.context.sku_name} · партия {data.context.lot} · версия акта {data.context.receipt_version}, версия товара {data.context.sku_version}</p><p>Текущий акт: принято {data.context.received}, брак {data.context.defective}, остаток {data.context.remaining}. Годен до {data.context.expires_on}.</p><p>Зарегистрированный EAN-13: {data.context.registered_ean||'Не указан'}</p>
 {canWrite&&<BrowserEANScanner sessionKey={cameraKey} disabled={busy||reading||cameraActive||!!pending} onCode={acceptCameraCode} onActive={cameraActivity}/>}
 {canWrite&&<fieldset className="receipt-evidence-fields" disabled={busy||reading||cameraActive||!!pending}><legend>Ручное доказательство</legend><label>EAN-13<input value={barcode} maxLength={200} onChange={e=>{setBarcode(e.target.value);setPreview(null);}}/></label><Button variant="secondary" className="secondary" type="button" onClick={check} disabled={!barcode}>Проверить EAN-13</Button>{preview?.matched&&<p>EAN-13 совпадает с зарегистрированным товаром.</p>}<label>Фото PNG/JPEG<input ref={photoInput} type="file" accept="image/png,image/jpeg" onChange={e=>choose(e.target.files?.[0])}/></label>{reading&&<p>Чтение фото…</p>}{photo&&<p>Выбрано: {photo.file_name}</p>}<label>Основание<textarea maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></label></fieldset>}
 {pending&&<p>Повтор отправит те же данные и версии. Обновление исходных данных отменит подготовленный повтор.</p>}{canWrite&&<button type="button" className="fat-button fat-button-primary primary" disabled={busy||reading||cameraActive} onClick={save}>{pending?'Повторить сохранение с тем же ключом':'Сохранить доказательство'}</button>}
 <h4>Сохранённые доказательства ({data.items.length})</h4>{data.items.map(row=><article className="receipt-evidence-record" key={row.id}><p>{row.note} · {date(row.created_at)} (МСК)</p><p>Снимок акта {row.snapshot.receipt_version}: принято {row.snapshot.received}, брак {row.snapshot.defective}, остаток {row.snapshot.remaining}. EAN-13: {row.snapshot.barcode_verified?'Совпадение с сохранённым артикулом':'Не подтверждался'}.</p>{row.attachment_id&&<a className="fat-button fat-button-secondary" href={`/api${endpoint}/photos/${encodeURIComponent(row.attachment_id)}/download`} download>Скачать фото доказательства</a>}</article>)}{!data.items.length&&<p>Доказательства ещё не сохранены.</p>}</>}
 </section>;
}
