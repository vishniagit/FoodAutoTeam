'use client';
import {useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import type {User} from '../lib/types';
import {SessionBoundary} from '../features/workspace/SessionBoundary';
import {CatalogField,type CatalogValue} from '../ui/CatalogField';
import {Button,ErrorNote} from '../ui';
import type {CatalogOption} from './PagedCatalogPicker';

type Props={user:User;value:CatalogOption|null;onChange:(value:CatalogOption|null)=>void;label:string;disabled?:boolean;autoOpen?:boolean};
/** Bridge the retained tools' explicit, versioned selection to the common field. */
export function CatalogProductPicker(props:Props){
 const [identity,setIdentity]=useState({user:props.user,generation:0});
 if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <SessionBoundary key={identity.generation} user={props.user}><Picker {...props}/></SessionBoundary>;
}
function Picker({user,value,onChange,label,disabled=false,autoOpen=false}:Props){
 const [error,setError]=useState(''),[refreshing,setRefreshing]=useState(false),alive=useRef(false),pending=useRef(false);
 const scope=JSON.stringify([user.id,user.tenant_id,user.roles,user.permissions]);
 useEffect(()=>{alive.current=true;return()=>{alive.current=false}},[]);
 const current=()=>alive.current&&user.permissions.includes('catalog.read')&&scope===JSON.stringify([user.id,user.tenant_id,user.roles,user.permissions]);
 function select(row:CatalogValue){
  if(!current()||disabled)return;
  if(!row.code||!Number.isSafeInteger(row.version)||Number(row.version)<1||!['active','draft'].includes(row.status??'')){setError('Не удалось подтвердить версию товара. Повторите поиск.');return}
  setError('');onChange({id:row.id,name:row.name,code:row.code,status:row.status as CatalogOption['status'],version:row.version!});
 }
 async function refresh(){
  if(!value||disabled||pending.current||!current())return;
  pending.current=true;setRefreshing(true);setError('');
  try{const row=await api<CatalogValue>('/catalog-options/'+encodeURIComponent(value.id));if(row.id!==value.id)throw new Error('Ответ относится к другому товару');if(current())select(row)}
  catch(e){if(current())setError(e instanceof Error?e.message:'Не удалось обновить выбранный товар')}
  finally{pending.current=false;if(current())setRefreshing(false)}
 }
 if(!user.permissions.includes('catalog.read'))return <p>Нет доступа к выбору товара.</p>;
 return <div data-ui="catalog-product-picker"><CatalogField label={label} value={value} autoOpen={autoOpen} disabled={disabled||refreshing} onChange={next=>{if(!next&&current()&&!disabled)onChange(null)}} onSelect={select}/>{error&&<ErrorNote>{error}</ErrorNote>}{value&&<div><p className="fat-muted">Выбрана версия {value.version}. Смена страницы поиска сохраняет выбор.</p><Button type="button" size="small" variant="secondary" disabled={disabled||refreshing} onClick={()=>void refresh()}>Обновить выбранный товар</Button></div>}</div>;
}
