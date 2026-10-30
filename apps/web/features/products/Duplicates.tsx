'use client';
import Link from 'next/link';
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query';
import {api} from '../../lib/api';
import {Badge,Button,ErrorState} from '../../ui';
import {useSession} from '../workspace/AppShell';
import {HelpHeading} from '../../ui/ContextHelp';
import {useConfirm} from '../../ui/Confirm';
import {useNotice} from '../../ui/Toast';
type Side={id:string;code:string;name:string;status:string;version:number;offers:{id:string;article:string;external_sku:string}[]};
type Pair={target:Side;source:Side;reasons:string[]};
// The same item imported twice: merge moves the copy's marketplace offers (and so its sales) to the working product.
export function ProductDuplicates({id}:{id:string}){
 const confirm=useConfirm(),[notice,inline]=useNotice();const user=useSession(),client=useQueryClient();
 const query=useQuery({queryKey:['product-duplicates',id],queryFn:()=>api<{items:Pair[]}>('/v2/products/'+id+'/duplicates')});
 const merge=useMutation({mutationFn:(p:Pair)=>api<{moved:number}>('/v2/products/merge','POST',{source_id:p.source.id,target_id:p.target.id,source_version:p.source.version,target_version:p.target.version}),
  onSuccess:r=>{notice(`Перенесено карточек: ${r.moved}.`);for(const key of ['product-duplicates','product','product-tab','products','products-attention'])void client.invalidateQueries({queryKey:[key]});}});
 if(!query.data?.items.length)return null;
 return <section className="fat-panel" data-help-anchor><HelpHeading as="h2" help={{id:'products-duplicates.8f874f0d'}}>Возможный дубль</HelpHeading>
  {query.data.items.map(p=>{const other=p.target.id===id?p.source:p.target,here=p.target.id===id;
   return <div key={other.id}><p><Link className="fat-link" href={'/products/'+other.id}>{other.name}</Link> <small className="fat-muted">{other.code}</small> {other.status==='archived'&&<Badge>архив</Badge>}<br/><small className="fat-muted">Похоже: {p.reasons.join(', ')}. Карточек площадок у копии: {p.source.offers.length} ({p.source.offers.map(o=>o.article||o.external_sku).join(', ')}).</small></p>
    {user.permissions.includes('catalog.write')&&<>{merge.error&&<ErrorState error={merge.error}/>}
     <Button variant="secondary" disabled={merge.isPending} onClick={async()=>{if(await confirm({title:`Перенести карточки «${p.source.name}» (${p.source.code}) в «${p.target.name}» (${p.target.code})?`,description:'Продажи копии будут считаться у рабочего товара, копия останется в архиве.',confirmLabel:'Перенести'}))merge.mutate(p);}}>{here?'Перенести её карточки сюда':'Перенести карточки в рабочий товар'}</Button></>}
   </div>;})}
  {inline}
 </section>;}
