import {api} from '../../lib/api';
import {opexMoney} from './opex';
export const cashRoot='/v2/finance/cash-ledger';
export const cashMoney=(value:string|null|undefined)=>value==null?'Не подтверждён':opexMoney(value);
export const cashKinds:Record<string,string>={opex:'Операционные расходы',salary:'Зарплата',tax:'Налоги',cogs_payment:'Оплата производства',transfer:'Перевод между счетами',financing:'Кредиты и займы',financial_expense:'Проценты и комиссии',marketplace_income:'Поступления площадок',other_income:'Другие поступления',unclassified:'Без статьи'};
export type CashDictionary={accounts:{code:string;name:string;version:number}[];categories:{code:string;name:string;kind:string;direction?:'in'|'out'|'both';pnl_code?:string|null;version?:number;active?:boolean}[];payroll_access:boolean;pnl_targets?:{code:string;label:string}[]};
export type CashOperation={id:string;version:number;paid_on:string;period:string;amount:string;account:string;direction:'in'|'out';kind:string;category_code:string;category:string;counterparty:string;note:string;vat:string|null;planned:boolean;review:boolean;links:Record<string,string>;source:Record<string,unknown>};
export type CashBody=Omit<CashOperation,'version'|'category'|'review'|'source'>&{version?:number;create_rule?:boolean};
export type CashJournal={items:CashOperation[];count:number;offset:number;has_more:boolean;payroll_access:boolean;protected_review_count?:number;since:string;until:string};
export type CashMonth={period:string;actual:string;plan:string;categories:{category:string;actual:string;plan:string;difference:string}[]};
export type CashAnalytics={since:string;until:string;review_count:number;matrix:CashMonth[];accrual:{count:number;opex:string;financial_expense:string;bank_ads:string;ads_source:string};cashflow:{code:string;name:string;opening:string|null;closing:string|null;calculated_closing?:string|null;movement_coverage_complete?:boolean;unresolved_rows?:number;opening_verified:boolean;planned_30:string;planned_60:string;months:{period:string;opening:string|null;income:string;payments:string;closing:string|null}[];forecast:null|{funding_gap:string;minimum_cash:string;closing_cash:string;daily:{day:string;balance:string}[]}}[]};
export type CashImport={id:string;version:number;applied:boolean;name:string;operations:number;needs_classification:number;invalid_rows:number;balance_differences:number;payroll_access:boolean;accounts:{code:string;name:string}[];issues:{sheet:string;line:number;account:string;problems:{code:string;column?:string}[]}[];balances:{sheet:string;line:number;account:string;expected:string;observed:string;difference:string}[];reports:{sheet:string;rows:number;posting:boolean|string;skipped_columns?:{column:string;code:string}[];rows_after_expenses?:number;not_payment_rows?:number}[];already_imported?:number;undated?:{period:string|null;count:number;amount:string}[]};
export type CashLabel={label:string;direction:'out'|'in';count:number;amount:string;source_id?:string|null;version?:number;rule_id?:string|null;applies_to?:'actual'|'plan'|'all'};
export function cashSum(values:readonly string[]){let cents=0n;for(const value of values){const negative=value.startsWith('-'),[whole,fraction='']=value.replace(/^-/, '').split('.');cents+=(negative?-1n:1n)*BigInt(whole+fraction.padEnd(2,'0').slice(0,2))}const absolute=cents<0n?-cents:cents;return (cents<0n?'-':'')+(absolute/100n).toString()+'.'+(absolute%100n).toString().padStart(2,'0')}
export async function prepareCashReceipt(file:File){
 if(/\.pdf$/i.test(file.name)){if(file.size>5*1024*1024)throw new Error('PDF не должен превышать 5 МБ');return file}
 if(!/\.(png|jpe?g)$/i.test(file.name)||file.size>20*1024*1024)throw new Error('Выберите JPEG или PNG до 20 МБ либо PDF до 5 МБ');
 const bitmap=await createImageBitmap(file);
 try{
  if(bitmap.width<32||bitmap.height<32||bitmap.width*bitmap.height>40000000)throw new Error('Выберите другое фото чека');
  const scale=Math.min(1,2000/bitmap.width,2000/bitmap.height),canvas=document.createElement('canvas');canvas.width=Math.round(bitmap.width*scale);canvas.height=Math.round(bitmap.height*scale);
  const context=canvas.getContext('2d');if(!context)throw new Error('Не удалось подготовить фото');context.fillStyle='#fff';context.fillRect(0,0,canvas.width,canvas.height);context.drawImage(bitmap,0,0,canvas.width,canvas.height);
  const content=await new Promise<Blob>((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject(new Error('Не удалось подготовить фото')),'image/jpeg',0.88));
  if(content.size>5*1024*1024)throw new Error('Фото превышает 5 МБ после подготовки');
  return new File([content],file.name.replace(/\.[^.]+$/,'').slice(0,190)+'.jpg',{type:'image/jpeg'});
 }finally{bitmap.close()}
}
export async function uploadCashReceipt(operation:CashOperation,file:File){
 if(file.size>5*1024*1024)throw new Error('Фото или документ не должен превышать 5 МБ');
 const ext=file.name.split('.').pop()?.toLowerCase(),mime=ext==='pdf'?'application/pdf':ext==='png'?'image/png':['jpg','jpeg'].includes(ext??'')?'image/jpeg':null;
 if(!mime)throw new Error('Выберите JPEG, PNG или PDF');
 const path='/attachments/cash_operation/'+encodeURIComponent(operation.id);
 const listing=await api<{object_version:number;attachments:{sha256:string}[]}>(path);
 const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer()))).map(byte=>byte.toString(16).padStart(2,'0')).join('');
 if(listing.attachments.some(item=>item.sha256===digest))return;
 const content=await new Promise<string>((resolve,reject)=>{const reader=new FileReader();reader.onerror=()=>reject(new Error('Не удалось прочитать чек'));reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.readAsDataURL(file)});
 await api(path,'POST',{object_version:listing.object_version,file_name:file.name,mime_type:mime,content_base64:content,note:'Чек к операции'});
}
