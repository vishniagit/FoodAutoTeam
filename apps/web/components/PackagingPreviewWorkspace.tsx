'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import type {SKU,User} from '../lib/types';
import type {CatalogOption} from './PagedCatalogPicker';
import {CatalogProductPicker} from './CatalogProductPicker';
import {HelpHeading} from '../ui/ContextHelp';
import {Button} from '../ui';

type Unit=number|string;
type Point=[Unit,Unit];
type Rect={x:Unit;y:Unit;width:Unit;height:Unit};
type Drawing={width:Unit;height:Unit;cuts:Point[][];folds:[Point,Point][];rects:(Rect&{fill:boolean;kind:string})[];texts:{x:Unit;y:Unit;text:string;size:Unit}[];panels:{name:string;safe:Rect}[]};
type Preview={status:string;source_versions:{sku:number;food:number};dimensions_mm:{width:string;height:string};missing_fields:string[];technical_complete:boolean;barcode:{value:string}|null;drawing:Drawing;limitations:string[]};
const fields={width_mm:['Ширина коробки',90,40,300],depth_mm:['Глубина коробки',60,30,200],height_mm:['Высота коробки',150,60,400],glue_mm:['Клеевой клапан',15,5,30],flap_mm:['Верхние и нижние клапаны',30,5,150],bleed_mm:['Вылеты',3,0,10],safe_mm:['Безопасное поле',4,2,20],sheet_width_mm:['Ширина листа',420,100,1000],sheet_height_mm:['Высота листа',297,100,1000]} as const;
type Field=keyof typeof fields;
type Parameters=Record<Field,string>;
type Body=Parameters&{sku_id:string;sku_version:number;food_version:number};
type Props={user:User;skus?:SKU[];revision?:number};
const factNames:Record<string,string>={ingredients:'состав',allergens:'аллергены',energy_kcal:'калорийность',protein_g:'белки',fat_g:'жиры',carbs_g:'углеводы',net_weight_g:'масса нетто',shelf_life_days:'срок годности',storage:'хранение',manufacturer_name:'изготовитель',manufacturer_address:'адрес изготовителя',facts_confirmed:'подтверждение сведений'};
function finite(value:Unit){return (typeof value==='number'||typeof value==='string'&&/^[0-9]+(?:\.[0-9]+)?$/.test(value))&&Number.isFinite(Number(value));}
function validDrawing(d:Drawing){
 if(!d||!finite(d.width)||!finite(d.height)||Number(d.width)<=0||Number(d.height)<=0||Number(d.width)>1000||Number(d.height)>1000)return false;
 const point=(p:Point)=>Array.isArray(p)&&p.length===2&&finite(p[0])&&finite(p[1])&&Number(p[0])>=0&&Number(p[1])>=0&&Number(p[0])<=Number(d.width)&&Number(p[1])<=Number(d.height);
 const rect=(r:Rect)=>!!r&&point([r.x,r.y])&&finite(r.width)&&finite(r.height)&&Number(r.width)>0&&Number(r.height)>0&&Number(r.x)+Number(r.width)<=Number(d.width)+.001&&Number(r.y)+Number(r.height)<=Number(d.height)+.001;
 return Array.isArray(d.cuts)&&d.cuts.length<=30&&d.cuts.every(c=>Array.isArray(c)&&c.length<=20&&c.length>=2&&c.every(point))&&Array.isArray(d.folds)&&d.folds.length<=30&&d.folds.every(f=>Array.isArray(f)&&f.length===2&&f.every(point))&&Array.isArray(d.rects)&&d.rects.length<=200&&d.rects.every(r=>rect(r)&&typeof r.fill==='boolean')&&Array.isArray(d.texts)&&d.texts.length<=500&&d.texts.every(t=>point([t.x,t.y])&&finite(t.size)&&Number(t.size)>0&&Number(t.size)<=20&&typeof t.text==='string'&&t.text.length<=1000)&&Array.isArray(d.panels)&&d.panels.length===4&&d.panels.every(p=>rect(p.safe));
}
function GeometryPreview({drawing:d}: {drawing:Drawing}){
 return <svg role="img" aria-label="Внутренний черновик развёртки коробки" viewBox={`0 0 ${d.width} ${d.height}`} width="100%" style={{maxHeight:650,border:'1px solid #d9e2e8'}}><title>Внутренний черновик · не для печати</title><rect width={d.width} height={d.height} fill="white"/>
 {d.panels.map((p,i)=><rect key={'safe'+i} x={p.safe.x} y={p.safe.y} width={p.safe.width} height={p.safe.height} fill="none" stroke="var(--neutral-400)" strokeWidth=".15" strokeDasharray="1 1"/>)}
 {d.cuts.map((points,i)=><polyline key={'cut'+i} points={points.map(point=>point.join(',')).join(' ')} fill="none" stroke="var(--danger)" strokeWidth=".25"/>)}
 {d.folds.map(([a,b],i)=><line key={'fold'+i} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke="var(--info)" strokeWidth=".2" strokeDasharray="2 1"/>)}
 {d.rects.map((r,i)=><rect key={'rect'+i} x={r.x} y={r.y} width={r.width} height={r.height} fill={r.fill?'black':'none'} stroke={r.fill?'none':'black'} strokeWidth=".1"/>)}
 {d.texts.map((t,i)=><text key={'text'+i} x={t.x} y={t.y} fontFamily="sans-serif" fontSize={t.size}>{t.text}</text>)}
 </svg>;
}

export function PackagingPreviewWorkspace(props:Props){
 const [identity,setIdentity]=useState({user:props.user,generation:0});if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});
 return <PreviewSelection key={identity.generation+':'+JSON.stringify([props.user.roles,props.user.permissions])} {...props}/>;
}
function PreviewSelection({user,revision}:Props){
 const [selected,setSelected]=useState<CatalogOption|null>(null);
 if(!user.permissions.includes('design.read'))return <p>Нет доступа к предпросмотру упаковки.</p>;
 return <div className="packaging-preview"><section className="panel" data-help-anchor><HelpHeading as="h2" help={{id:'packaging-preview-workspace.0e6fe611'}}>Параметрический прототип коробки</HelpHeading><p>Внутренний черновик · не для печати. Производство проверяет конструкцию и допуски. PDF содержит векторный макет в миллиметрах; утверждение этикетки выполняется отдельно.</p><CatalogProductPicker user={user} value={selected} onChange={setSelected} label="Товар для развёртки"/></section>{selected?<PackagingPreviewSession key={selected.id+':'+selected.version+':'+(revision||0)} user={user} sku={selected}/>:<p>Выберите товар явно для построения развёртки.</p>}</div>;
}
function PackagingPreviewSession({user,sku}:{user:User;sku:CatalogOption}){
 const [parameters,setParameters]=useState<Parameters>(()=>Object.fromEntries(Object.entries(fields).map(([key,value])=>[key,String(value[1])])) as Parameters);
 const [sources,setSources]=useState<{sku:CatalogOption;food:{version:number}}|null>(null),[preview,setPreview]=useState<{result:Preview;body:Body}|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const alive=useRef(true),sequence=useRef(0),pending=useRef(false),scope=JSON.stringify([user.roles,user.permissions]);
 const current=useCallback((token:number)=>alive.current&&token===sequence.current&&JSON.stringify([user.roles,user.permissions])===scope&&user.permissions.includes('design.read')&&user.permissions.includes('catalog.read'),[user,scope]);
 const sourceVersions=useCallback(async(token:number)=>{
  const latest=await api<CatalogOption>('/catalog-options/'+encodeURIComponent(sku.id));if(!current(token))return null;
  if(latest.status==='archived')throw new Error('Архивный товар не используется для нового черновика.');
  if(latest.version!==sku.version)throw new Error('Товар изменился. Обновите выбранный товар и повторите построение.');
  const food=await api<{version:number}>('/food-specs/'+encodeURIComponent(sku.id));if(!current(token))return null;
  return {sku:latest,food};
 },[sku.id,sku.version,current]);
 useEffect(()=>{alive.current=true;let active=true;const requests=sequence;const token=++requests.current;
  async function load(){try{const value=await sourceVersions(token);if(active&&value&&current(token))setSources(value);}catch(e){if(active&&current(token))setError(e instanceof Error?e.message:'Не удалось загрузить версии источников');}}
  void load();return()=>{active=false;alive.current=false;requests.current++;};
 },[sourceVersions,current]);
 async function reload(){if(pending.current)return;pending.current=true;const token=++sequence.current;setBusy(true);setError('');setPreview(null);try{const value=await sourceVersions(token);if(value&&current(token))setSources(value);}catch(e){if(current(token))setError(e instanceof Error?e.message:'Ошибка источников');}finally{if(current(token)){pending.current=false;setBusy(false);}}}
 async function generate(event:React.FormEvent){event.preventDefault();if(pending.current||!sources)return;pending.current=true;const token=++sequence.current;setBusy(true);setError('');setPreview(null);
  try{const value=await sourceVersions(token);if(!value||!current(token))return;setSources(value);const body={...parameters,sku_id:sku.id,sku_version:value.sku.version,food_version:value.food.version};
   const result=await api<Preview>('/packaging-preview','POST',body);if(!current(token))return;
   if(result.status!=='internal_draft'||!validDrawing(result.drawing)||result.source_versions?.sku!==body.sku_version||result.source_versions?.food!==body.food_version)throw new Error('Сервер вернул неподходящий черновик или геометрию');setPreview({result,body});
  }catch(e){if(current(token))setError(e instanceof Error?e.message:'Не удалось построить развёртку');}finally{if(current(token)){pending.current=false;setBusy(false);}}
 }
 async function download(){if(!preview||pending.current)return;pending.current=true;const token=++sequence.current;setBusy(true);setError('');
  try{const value=await sourceVersions(token);if(!value||!current(token))return;setSources(value);
   if(value.sku.version!==preview.body.sku_version||value.food.version!==preview.body.food_version)throw new Error('Источники PDF изменились. Повторите построение развёртки вручную.');
   const response=await fetch('/api/packaging-preview/pdf',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(preview.body),cache:'no-store'});if(!current(token))return;
   if(!response.ok){const data=await response.json().catch(()=>({}));throw new Error(typeof data.detail==='string'?data.detail:'Не удалось экспортировать PDF');}
   if(response.headers.get('content-type')?.split(';')[0]!=='application/pdf')throw new Error('Сервер не вернул PDF');const blob=await response.blob();if(!current(token))return;
   const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download=value.sku.code.replace(/[^A-Za-z0-9._-]/g,'_')+'-internal-draft.pdf';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(e){if(current(token)){setPreview(null);setError(e instanceof Error?e.message:'Ошибка экспорта; повторите построение');}}finally{if(current(token)){pending.current=false;setBusy(false);}}
 }
 return <section className="panel packaging-preview"><h3>{sku.code} · {sku.name}</h3><p>Источник: товар v{sources?.sku.version??sku.version} · спецификация {sources?'v'+sources.food.version:'загружается'}. EAN-13 берётся только из зарегистрированного товара при расчёте; новый код не назначается.</p><button type="button" className="fat-button fat-button-secondary secondary" disabled={busy} onClick={reload}>Обновить источники развёртки</button>
 <form className="calendar-form" onSubmit={generate}><fieldset disabled={busy||!sources||sku.status==='archived'}>{Object.entries(fields).map(([key,[name,,min,max]])=><label key={key}>{name}, мм<input aria-label={name+', мм'} type="number" step="0.01" min={min} max={max} required value={parameters[key as Field]} onChange={event=>{setParameters(previous=>({...previous,[key]:event.target.value}));setPreview(null);setError('');}}/></label>)}<Button variant="primary" className="primary">Построить развёртку</Button></fieldset></form>
 {error&&<p className="error" role="alert">{error}</p>}{preview&&<><p>Размер с вылетами: {preview.result.dimensions_mm.width} × {preview.result.dimensions_mm.height} мм · товар v{preview.body.sku_version} · сведения v{preview.body.food_version}.</p>{!preview.result.technical_complete&&<p>Сведения неполные или не подтверждены: {preview.result.missing_fields.map(key=>factNames[key]||key).join(', ')}.</p>}<p>Красный — рез; синий — сгиб; серый — безопасная зона. DataMatrix обозначен резервной зоной; код не создан. {preview.result.barcode?'EAN-13 взят из каталога: '+preview.result.barcode.value:'EAN-13 отсутствует в каталоге.'}</p><GeometryPreview drawing={preview.result.drawing}/>{preview.result.limitations.map((text,index)=><p key={index} className="panel-note">{text}</p>)}<Button variant="secondary" className="secondary" disabled={busy} onClick={download}>Скачать черновик PDF</Button></>}
 </section>;
}
