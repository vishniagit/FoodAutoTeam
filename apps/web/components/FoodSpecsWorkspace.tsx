'use client';
import {useEffect,useRef,useState} from 'react';
import {api} from '../lib/api';
import {type SKU,type User} from '../lib/types';
import {PagedCatalogPicker,type CatalogOption} from './PagedCatalogPicker';
import {HelpHeading} from '../ui/ContextHelp';
import {Button,Skeleton} from '../ui';

const textFields={ingredients:'Состав',storage:'Условия хранения',manufacturer_name:'Название изготовителя',manufacturer_address:'Адрес изготовителя',source_note:'Источник сведений / примечание'};
const numericFields={energy_kcal:'Энергия, ккал / 100 г',protein_g:'Белки, г / 100 г',fat_g:'Жиры, г / 100 г',carbs_g:'Углеводы, г / 100 г',net_weight_g:'Масса нетто, г',shelf_life_days:'Срок годности, дней'};
type TextKey=keyof typeof textFields;
type NumberKey=keyof typeof numericFields;
type Spec={version:number;sku_id:string;sku_status:string;facts_confirmed:boolean;allergens:string[]|null;missing_fields:string[];technical_complete:boolean}&Record<TextKey,string|null>&Record<NumberKey,string|number|null>;
const names:Record<string,string>={...textFields,...numericFields,allergens:'Аллергены',facts_confirmed:'Подтверждение фактических сведений'};
type Props={user:User;skus?:SKU[];notify?:(message:string)=>void};
export function FoodSpecsWorkspace(props:Props){const [identity,setIdentity]=useState({user:props.user,generation:0});if(identity.user!==props.user)setIdentity({user:props.user,generation:identity.generation+1});return <FoodSelection key={identity.generation+'|'+JSON.stringify([props.user.roles,props.user.permissions])} {...props}/>;}
function FoodSelection({user,notify}:Props){
 const [selected,setSelected]=useState<CatalogOption|null>(null),[revision,setRevision]=useState(0);
 if(!user.permissions.includes('catalog.read'))return <p>Нет доступа к спецификации товара.</p>;
 return <div className="food-specs-workspace"><section className="panel" data-help-anchor><HelpHeading as="h2" help={{id:'food-specs-workspace.aaf8134b'}}>Техническая спецификация пищевого товара</HelpHeading><PagedCatalogPicker user={user} value={selected} onChange={setSelected} label="Товар спецификации"/></section>{selected?<FoodSpecsWorkspaceSession key={selected.id+'|'+selected.version+'|'+revision} user={user} notify={notify} selected={selected} onRefresh={()=>setRevision(value=>value+1)}/>:<section className="panel"><p className="empty">Выберите товар для просмотра спецификации.</p></section>}</div>;
}
function FoodSpecsWorkspaceSession({user,notify,selected,onRefresh}:{user:User;notify?:(message:string)=>void;selected:CatalogOption;onRefresh:()=>void}){
  const skuId=selected.id;
  const lifetime=useRef({active:false});
  const [draft,setDraft]=useState<Spec|null>(null),[saved,setSaved]=useState<Spec|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[allergenText,setAllergenText]=useState('');
  const writable=user.permissions.includes('catalog.write');
  useEffect(()=>{let active=true;const scope=lifetime.current;scope.active=true;if(skuId)api<Spec>(`/food-specs/${skuId}`).then(data=>{if(active){setDraft(data);setSaved(data);setAllergenText(data.allergens?.join('\n')||'');}}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;scope.active=false;};},[skuId,user]);
  async function save(){const scope=lifetime.current;if(!draft||busy||!writable||draft.sku_status==='archived'||!scope.active)return;setBusy(true);setError('');try{const payload={version:draft.version,facts_confirmed:draft.facts_confirmed,allergens:draft.allergens===null?null:allergenText.split('\n').map(value=>value.trim()).filter(Boolean),...Object.fromEntries(Object.keys(textFields).map(key=>[key,draft[key as TextKey]||null])),...Object.fromEntries(Object.keys(numericFields).map(key=>[key,draft[key as NumberKey]===''?null:draft[key as NumberKey]]))};const data=await api<Spec>(`/food-specs/${skuId}`,'PUT',payload);if(!scope.active)return;setDraft(data);setSaved(data);setAllergenText(data.allergens?.join('\n')||'');notify?.('Технические сведения сохранены');}catch(e){if(scope.active)setError(e instanceof Error?e.message:'Ошибка сохранения');}finally{if(scope.active)setBusy(false);}}
  return <div className="food-specs-workspace">{error&&<div className="error" role="alert">{error}</div>}
    <section className="panel"><div className="panel-heading"><h2>{selected.code} · {selected.name}</h2>{draft&&<span className="tag gray">Спецификация v{draft.version} · версия товара {selected.version}</span>}</div>
      <button type="button" className="fat-button fat-button-secondary secondary" disabled={busy} onClick={onRefresh}>Обновить спецификацию</button>
      <p className="panel-note">Заполняйте по подтверждённым данным изготовителя. Пищевая ценность указывается на 100 г. Эта форма проверяет заполненность, а юридическая и лабораторная проверка выполняются отдельно.</p>
      {!draft?<Skeleton label="Загрузка спецификации" lines={2}/>:<form onSubmit={e=>{e.preventDefault();save();}}>
        <fieldset disabled={!writable||busy||draft.sku_status==='archived'} className="food-spec-form">
          {Object.entries(textFields).map(([key,label])=><label key={key} className={key==='ingredients'||key==='storage'?'food-spec-wide':''}>{label}<textarea value={draft[key as TextKey]||''} maxLength={key==='ingredients'?4000:key==='manufacturer_name'?300:key==='manufacturer_address'?1000:2000} rows={key==='ingredients'?3:2} onChange={e=>setDraft({...draft,[key]:e.target.value})}/></label>)}
          <label className="food-spec-wide">Аллергены, по одному в строке<textarea rows={3} disabled={draft.allergens===null} value={allergenText} onChange={e=>setAllergenText(e.target.value)}/><span className="food-spec-check"><input type="checkbox" checked={draft.allergens!==null} onChange={e=>setDraft({...draft,allergens:e.target.checked?[]:null})}/>Перечень аллергенов проверен (пустой перечень — подтверждено отсутствие)</span></label>
          {Object.entries(numericFields).map(([key,label])=><label key={key}>{label}<input type="number" step={key==='shelf_life_days'?1:'.01'} min={key==='net_weight_g'?'.01':key==='shelf_life_days'?1:0} max={key==='shelf_life_days'?3650:key==='net_weight_g'?10000000:key==='energy_kcal'?10000:100} value={draft[key as NumberKey]??''} onChange={e=>setDraft({...draft,[key]:e.target.value})}/></label>)}
          <label className="food-spec-wide food-spec-check"><input type="checkbox" checked={draft.facts_confirmed} onChange={e=>setDraft({...draft,facts_confirmed:e.target.checked})}/>Фактические сведения проверены по источнику</label>
          {writable&&<Button variant="primary" className="primary" type="submit">{busy?'Сохранение…':'Сохранить спецификацию'}</Button>}
        </fieldset>
        {draft.sku_status==='archived'&&<p className="panel-note">Архивный товар доступен для просмотра.</p>}
      </form>}
    </section>
    {saved&&<section className="panel" data-help-anchor><div className="panel-heading"><HelpHeading as="h2" help={{id:'food-specs-workspace.83e88eee'}}>Заполненность сохранённых данных</HelpHeading><span className={'tag '+(saved.technical_complete?'green':'orange')}>{saved.technical_complete?'Технические поля заполнены':'Есть пропуски'}</span></div>{saved.missing_fields.length>0?<ul>{saved.missing_fields.map(key=><li key={key}>{names[key]||key}</li>)}</ul>:<p>Технические поля заполнены и подтверждены пользователем.</p>}<p className="panel-note">Срок годности здесь — факт для будущего макета упаковки. Параметр срока годности в политике закупок задаётся отдельно и не меняется автоматически.</p></section>}
  </div>;
}
