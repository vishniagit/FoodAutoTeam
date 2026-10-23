'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {User,date} from '../lib/types';
import {HelpHeading} from '../ui/ContextHelp';

type Kind='sample'|'contract'|'quality_claim';
type Attachment={id:string;file_name:string;mime_type:string;size:number;sha256:string;note:string;creator:string;created_at:string;object_version:number};
type Listing={object_version:number;storage:string;can_upload:boolean;attachments:Attachment[]};
const domain:Record<Kind,string>={sample:'samples',contract:'suppliers',quality_claim:'procurement'};
const mimeByExtension:Record<string,string>={pdf:'application/pdf',png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',txt:'text/plain'};

type AttachmentsWorkspaceProps={user:User;objectType:Kind;objectId:string;objectVersion:number;onChange?:(version:number)=>void|Promise<void>};
export function AttachmentsWorkspace(props:AttachmentsWorkspaceProps){
 const resource=props.objectType+':'+props.objectId+':'+props.objectVersion;
 const [session,setSession]=useState({user:props.user,resource,key:0});
 if(session.user!==props.user||session.resource!==resource)setSession({user:props.user,resource,key:session.key+1});
 return <AttachmentsWorkspaceSession key={session.key} {...props}/>;
}
function AttachmentsWorkspaceSession({user,objectType,objectId,objectVersion,onChange}:AttachmentsWorkspaceProps){
 const [files,setFiles]=useState<Attachment[]>([]),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[currentVersion,setCurrentVersion]=useState(objectVersion),[canUpload,setCanUpload]=useState(false);
 const formRef=useRef<HTMLFormElement>(null);
 const alive=useRef(false);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
 const path='/attachments/'+objectType+'/'+encodeURIComponent(objectId);
 const writable=user.permissions.includes(domain[objectType]+'.write');
 const load=useCallback(async()=>{const result=await api<Listing>(path);setFiles(result.attachments);setCurrentVersion(result.object_version);setCanUpload(result.can_upload);},[path]);
 useEffect(()=>{let active=true;api<Listing>(path).then(result=>{if(active){setFiles(result.attachments);setCurrentVersion(result.object_version);setCanUpload(result.can_upload);}}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[path]);
 async function upload(event:React.FormEvent<HTMLFormElement>){
  event.preventDefault();const values=new FormData(event.currentTarget);const file=values.get('file');if(!(file instanceof File)||!file.size)return;
  if(file.size>5*1024*1024){setError('Файл превышает 5 МБ');return;}
  const mime=mimeByExtension[file.name.split('.').pop()?.toLowerCase()||''];
  if(!mime){setError('Выберите PDF, PNG, JPEG или TXT');return;}
  setBusy(true);setError('');setNotice('');try{
   const content=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onerror=()=>reject(new Error('Не удалось прочитать файл'));reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.readAsDataURL(file);});
   if(!alive.current)return;
   const result=await api<{parent_version:number;duplicate:boolean}>(path,'POST',{object_version:objectVersion,file_name:file.name,mime_type:mime,content_base64:content,note:String(values.get('note')||'')});
   if(!alive.current)return;
   formRef.current?.reset();await load();await onChange?.(result.parent_version);setNotice(result.duplicate?'Этот файл уже есть во вложениях.':'Вложение сохранено.');
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 async function download(file:Attachment){setError('');try{
  const response=await fetch('/api/attachments/'+file.id+'/download',{cache:'no-store'});
  if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(typeof body.detail==='string'?body.detail:'Не удалось скачать вложение');}
  const blob=await response.blob();if(!alive.current)return;const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download=file.file_name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }catch(e){setError((e as Error).message);}}
 return <section aria-label="Вложения объекта" data-help-anchor>
  <HelpHeading as="h3" help={{id:'attachments-workspace.bac10f46'}}>Вложения</HelpHeading><p className="muted">Фото, документы и протоколы хранятся с контрольной суммой и версией объекта. Загруженный файл сохраняется в истории.</p>
  {error&&<div role="alert" className="error">{error}</div>}
  {notice&&<p role="status">{notice}</p>}
  {files.length===0?<p className="muted">Вложений пока нет.</p>:<ul>{files.map(file=><li key={file.id}><button className="fat-button fat-button-secondary" type="button" onClick={()=>download(file)}>{file.file_name}</button> · {Math.ceil(file.size/1024)} КБ · версия {file.object_version} · {date(file.created_at)}{file.note&&<p>{file.note}</p>}<small title={file.sha256}>SHA-256: {file.sha256.slice(0,16)}… · {file.creator}</small></li>)}</ul>}
  {currentVersion!==objectVersion&&<p role="status">Объект изменился. Обновите карточку перед загрузкой.</p>}
  {writable&&canUpload&&<form ref={formRef} onSubmit={upload}><div className="operation-fields"><label>Файл до 5 МБ<input name="file" type="file" accept=".pdf,.png,.jpg,.jpeg,.txt" required disabled={busy}/></label><label>Описание вложения<textarea name="note" maxLength={2000} disabled={busy}/></label></div><p className="muted">PNG: RGB/RGBA, 32–4096 пикселей; изображения до 4 Мп. TXT: UTF-8.</p><button className="fat-button fat-button-primary primary" type="submit" disabled={busy||currentVersion!==objectVersion}>{busy?'Загрузка…':'Добавить вложение'}</button></form>}
 </section>;
}
