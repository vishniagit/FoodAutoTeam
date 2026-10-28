'use client';
import {useEffect,useRef,useState} from 'react';
import type {SKU,User} from '../lib/types';
import {Button} from '../ui';

type Props={user:User;items:Pick<SKU,'id'|'version'>[]};
export function CatalogExport(props:Props){
 const [identity,setIdentity]=useState({user:props.user,key:0});
 if(identity.user!==props.user)setIdentity({user:props.user,key:identity.key+1});
 const selection=JSON.stringify(props.items.map(row=>[row.id,row.version]));
 return <ExportSession key={`${identity.key}:${JSON.stringify(props.user.permissions)}:${selection}`} {...props}/>;
}
function ExportSession({user,items}:Props){
 const alive=useRef(false),pending=useRef(false),controller=useRef<AbortController|null>(null),url=useRef<string|null>(null);
 const [busy,setBusy]=useState(false),[download,setDownload]=useState<string|null>(null),[error,setError]=useState('');
 useEffect(()=>{alive.current=true;return()=>{alive.current=false;controller.current?.abort();if(url.current)URL.revokeObjectURL(url.current);};},[]);
 const readable=user.permissions.includes('catalog.read');
 async function prepare(){
  if(!readable||pending.current||items.length<1||items.length>500)return;
  pending.current=true;setBusy(true);setError('');setDownload(null);
  if(url.current){URL.revokeObjectURL(url.current);url.current=null;}
  const request=new AbortController();controller.current=request;
  try{
   const response=await fetch('/api/catalog-export/xlsx',{method:'POST',cache:'no-store',signal:request.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify({items:items.map(row=>({sku_id:row.id,version:row.version}))})});
   if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(typeof body.detail==='string'?body.detail:`Не удалось выгрузить каталог (${response.status})`);}
   if(response.headers.get('content-type')!=='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')throw new Error('Сервер вернул неподдерживаемый формат файла');
   const blob=await response.blob();if(blob.size>5*1024*1024||blob.size===0)throw new Error('Размер выгрузки недопустим');
   if(!alive.current)return;const fileUrl=URL.createObjectURL(blob);url.current=fileUrl;setDownload(fileUrl);
  }catch(e){if(alive.current)setError(e instanceof Error?e.message:'Не удалось подготовить выгрузку');}
  finally{pending.current=false;if(alive.current)setBusy(false);}
 }
 if(!readable)return null;
 return <div className="catalog-export"><Button variant="secondary" className="secondary" disabled={busy||items.length===0||items.length>500} onClick={prepare}>{busy?'Готовим XLSX…':`Выгрузить выбранные товары · ${items.length}`}</Button><p>Выгружается текущая выборка, до 500 товаров. Себестоимость доступна по правам финансов или изменения каталога. Файл можно вернуть через предпросмотр матрицы товаров; связи с площадками и статусы не применяются автоматически.</p>{items.length>500&&<p>Сократите выборку фильтром до 500 товаров.</p>}{download&&<a className="fat-button fat-button-ghost text-button" href={download} download="slimteam-catalog.xlsx">Скачать XLSX · {items.length} товаров</a>}{error&&<p className="error" role="alert">{error}</p>}</div>;
}
