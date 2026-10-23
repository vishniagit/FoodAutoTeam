import type {CatalogOption} from '../../components/PagedCatalogPicker';
export type CreativeKind='packaging'|'cards';
export type CardKind='hero'|'features'|'lifestyle';
export const cardKinds:Record<CardKind,{title:string;note:string}>={hero:{title:'Главное фото',note:'Товар крупно, чистый фон'},features:{title:'Инфографика',note:'Особенности и согласованные подписи'},lifestyle:{title:'В окружении',note:'Атмосфера и сценарий использования'}};
export type Reference={id:string;name:string;image_url:string|null;width:number;height:number};
export type PackagingProject={id:string;title:string;image_url:string;result_asset_id:string;version:number;status?:string;deliverable?:string;card_kind?:CardKind};
export type PackagingForm={keep_brand_logo?:boolean;mode:'create'|'refine';instructions:string;packaging:'pouch'|'box'|'jar'|'bottle'|'label';style:'minimal'|'natural'|'premium'|'bright';deliverable:'mockup'|'artwork'|'product_card';card_kind?:CardKind;audience?:string;variants:number;width_mm:number;height_mm:number;palette:string;material:string;preserve:string;front_text:string};
export const defaultPackaging:PackagingForm={mode:'create',instructions:'',packaging:'pouch',style:'natural',deliverable:'mockup',variants:1,width_mm:120,height_mm:200,palette:'',material:'',preserve:'',front_text:''};
export const defaultProductCard:PackagingForm={...defaultPackaging,deliverable:'product_card',card_kind:'hero',audience:'',style:'minimal'};
export const creativeDefaults=(kind:CreativeKind)=>kind==='cards'?defaultProductCard:defaultPackaging;
export function comparisonImages(current:PackagingProject|null,references:Reference[],projects:PackagingProject[]){
 const images=[...references.map(r=>({id:r.id,title:r.name,image_url:r.image_url,kind:'Референс'})),...projects.map(p=>({id:p.result_asset_id,title:p.title,image_url:p.image_url,kind:'Сохранённый вариант'}))];
 return images.filter((image,index)=>image.image_url&&image.id!==current?.result_asset_id&&images.findIndex(other=>other.id===image.id)===index);
}
export function packagingPayload(sku:CatalogOption,form:PackagingForm,references:Reference[]){
 if(sku.status==='archived')throw new Error('Товар в архиве. Выберите активный товар.');
 if(form.deliverable==='product_card'&&!Object.hasOwn(cardKinds,form.card_kind??''))throw new Error('Выберите тип карточки товара.');
 if(form.instructions.trim().length<3)throw new Error('Опишите идею или изменения: минимум 3 символа.');
 if(!Number.isInteger(form.width_mm)||form.width_mm<40||form.width_mm>400||!Number.isInteger(form.height_mm)||form.height_mm<40||form.height_mm>500)throw new Error('Ширина: 40–400 мм, высота: 40–500 мм, целые числа.');
 if(form.keep_brand_logo&&!references.length)throw new Error('Добавьте базовую карточку с логотипом SlimTeam в референсы.');
 if(form.mode==='refine'&&!references.length)throw new Error(form.deliverable==='product_card'?'Добавьте фото-основу для изменения карточки.':'Добавьте изображение-основу для изменения упаковки.');
 if(references.length>3||new Set(references.map(r=>r.id)).size!==references.length)throw new Error('Выберите до трёх разных референсов.');
 if(![1,2,3].includes(form.variants))throw new Error('Можно создать от одного до трёх вариантов.');
 return {...form,instructions:form.instructions.trim(),sku_id:sku.id,sku_version:sku.version,source_asset_ids:references.map(r=>r.id)};
}
export function referenceError(files:File[],remaining:number){
 if(files.length>remaining)return 'Можно добавить ещё '+remaining+' референса. Всего — не более трёх.';
 if(files.some(file=>!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>8*1024*1024))return 'Нужны PNG, JPEG или WebP до 8 МБ каждый.';
 return '';
}
export async function referencePNG(file:File){
 const error=referenceError([file],1);if(error)throw new Error(error);
 const bitmap=await createImageBitmap(file);
 try{const scale=Math.min(1,1600/bitmap.width,1600/bitmap.height),canvas=document.createElement('canvas');canvas.width=Math.max(32,Math.round(bitmap.width*scale));canvas.height=Math.max(32,Math.round(bitmap.height*scale));const context=canvas.getContext('2d');if(!context)throw new Error('Не удалось обработать изображение.');context.fillStyle='#fff';context.fillRect(0,0,canvas.width,canvas.height);context.drawImage(bitmap,0,0,canvas.width,canvas.height);return canvas.toDataURL('image/png');}finally{bitmap.close();}
}
