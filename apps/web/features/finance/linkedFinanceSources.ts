import {cashRoot,cashSum,type CashLabel} from './cash';
export const linkedSourcesRoot=cashRoot+'/linked-sources';
export const teamFinanceUrl='https://docs.google.com/spreadsheets/d/19Ht20sFn7zjRpRzZvLX4FgQA62E-dPuyaJ3RhV-VMkk/edit';
export const linkedSheetProfiles=[
 {name:'затраты факт',title:'Факт расходов',note:'Платежи с датой и месяцем начисления'},
 {name:'план затрат',title:'План расходов',note:'Планы по месяцам; день оплаты не придумывается'},
 {name:'ДДС',title:'Сверка движения денег',note:'Контрольные остатки и движения по счетам'},
] as const;
export type LinkedSourceSchedule={hour:number;minute:number;timezone:'Europe/Moscow'};
export type LinkedFinanceSource={id:string;name:string;url:string;version:number;enabled:boolean;private:boolean;profile?:'team_finance_v1';selected_sheets:string[];account_mapping?:Record<string,string>;schedule:LinkedSourceSchedule;last_checked_at:string|null;last_success_at:string|null;last_changed_at:string|null;factual_data_date?:string|null;last_error_code:string|null;next_run_at:string|null;latest_run_id:string|null;initial_accepted_at:string|null;status:string};
export type LinkedSourceBody={name:string;url:string;selected_sheets:string[];private:true;profile:'team_finance_v1';account_mapping:Record<string,string>;schedule:LinkedSourceSchedule;legacy_import_id?:string};
export type LinkedPreviewSummary={new:number;changed:number;conflicts:number;unchanged:number;invalid:number};
export type LinkedPreviewValue={paid_on?:string|null;period?:string|null;account?:string;amount?:string|null;direction?:'in'|'out';category?:string;category_code?:string;kind?:string;counterparty?:string;note?:string;planned?:boolean;source?:{sheet?:string;line?:number;row?:number;label?:string;article_label?:string;original_account?:string;[key:string]:unknown}};
export type LinkedPreviewRow={id:string;target_type:'operation'|'plan';action:'new'|'changed'|'conflict'|'unchanged'|'invalid';reason:string|null;before:LinkedPreviewValue|null;after:LinkedPreviewValue;target_id:string|null;target_version:number|null;issues:(string|{code?:string;message?:string})[];selected_default:boolean;can_apply:boolean;review_action?:'acknowledge_missing'};
export type LinkedFinancePreview={id:string;source_id:string;source_version:number;preview_hash:string;summary:LinkedPreviewSummary;rows:LinkedPreviewRow[];can_apply:boolean;factual_data_date?:string|null;semantic_errors?:{sheet:string;cell?:string;code:string;blocking?:boolean;scope?:string}[];source_warnings?:{sheet:string;line:number;account?:string;problems:{code:string;column?:string}[]}[];balances?:{sheet:string;line:number;account:string;expected:string;observed:string;difference:string}[]};
export type LinkedSourceRun={id:string;source_id:string;source_version:number;created_at:string;preview_hash:string;summary:LinkedPreviewSummary;applied_rows:number;factual_data_date?:string|null};
export type LinkedSourceJob={id:string;state:string;error_code?:string|null;next_attempt_at?:string|null};
export type LinkedSourceRuns={items:LinkedSourceRun[];job:LinkedSourceJob|null};
export type LinkedApplyResult={id:string;source_id:string;created:number;changed:number;unchanged:number;enabled:boolean;version:number};
export type CashArticleRule={id:string;version:number;match_text:string;label?:string|null;category_code:string;kind:string;direction?:'in'|'out';source_id?:string|null;applies_to?:'actual'|'plan'|'all';match_type?:string};
export type CashRuleChoice={label:string;direction:'in'|'out';category_code:string;kind:string;source_id?:string;applies_to:'actual'|'plan'|'all';version:number};
export type CashRulePreview={preview_hash:string;id?:string|null;version:number;operations:number;monthly_plans:number;amounts:{actual:string;plan:string;combined:string};protected_count:number};
export const sourceErrorText:Record<string,string>={source_access_required:'Не удалось открыть таблицу. Проверьте доступ по ссылке.',owner_access_revoked:'Личный финансовый допуск владельца отозван. Требуется новый ответственный.',source_rate_limit:'Источник ограничил частоту запросов. Проверка будет повторена.',source_timeout:'Таблица не ответила вовремя. Повторите проверку позже.',source_http_error:'Источник временно недоступен.',source_network_error:'Не удалось получить таблицу. Повторите проверку позже.',invalid_workbook:'Файл не удалось прочитать как таблицу.',source_too_large:'Таблица превышает допустимый размер источника.',missing_sheet:'Один из выбранных листов отсутствует. Проверьте состав источника.',schema_changed:'Структура таблицы изменилась. Проверьте листы и настройки.'};
export function linkedSourceStatus(source:LinkedFinanceSource){
 if(source.last_error_code==='source_access_required'||source.last_error_code==='owner_access_revoked')return {label:'Нужен доступ',tone:'warning'};
 if(source.last_error_code==='schema_changed'||source.last_error_code==='missing_sheet')return {label:'Изменилась структура',tone:'warning'};
 const states:Record<string,{label:string;tone:string}>={queued:{label:'В очереди проверки',tone:'neutral'},running:{label:'Проверяем источник',tone:'neutral'},needs_initial_review:{label:'Нужна первая проверка',tone:'warning'},needs_review:{label:'Есть изменения для проверки',tone:'warning'},failed:{label:'Проверка не завершена',tone:'warning'},disabled:{label:'Ежедневная проверка выключена',tone:'neutral'}};
 return states[source.status]??(source.enabled?{label:'Подключён',tone:'success'}:{label:'Предпросмотр готов',tone:'neutral'});
}
export function sourceTime(value:string|null|undefined,dateOnly=false){
 if(!value)return 'Нет данных';
 const parsed=new Date(dateOnly?value.slice(0,10)+'T12:00:00Z':value);
 if(Number.isNaN(parsed.getTime()))return 'Нет данных';
 return new Intl.DateTimeFormat('ru-RU',{timeZone:'Europe/Moscow',day:'2-digit',month:'2-digit',year:'numeric',...(dateOnly?{}:{hour:'2-digit',minute:'2-digit'})}).format(parsed);
}
export function sourceMonth(value:string|null|undefined){if(!value||!/^\d{4}-\d{2}/.test(value))return 'Месяц не определён';return new Intl.DateTimeFormat('ru-RU',{month:'long',year:'numeric',timeZone:'Europe/Moscow'}).format(new Date(value.slice(0,7)+'-01T12:00:00Z'))}
export function sourceSchedule(schedule:LinkedSourceSchedule){return String(schedule.hour).padStart(2,'0')+':'+String(schedule.minute).padStart(2,'0')+' · Москва'}
export function previewLabel(row:LinkedPreviewRow){return String(row.after.source?.label??row.after.source?.article_label??row.after.category??'Без статьи')}
export function previewEligible(row:LinkedPreviewRow){return row.can_apply&&row.action!=='unchanged'&&row.action!=='invalid'}
export function previewMoney(value:string|null|undefined){return value!=null&&/^-?\d+(?:\.\d{1,2})?$/.test(value)?value:null}
export type LinkedPreviewGroup={key:string;label:string;period:string|null;target:'operation'|'plan';direction:'in'|'out';rows:LinkedPreviewRow[];before:string|null;after:string|null};
export function groupLinkedPreview(rows:LinkedPreviewRow[]):LinkedPreviewGroup[]{
 const groups=new Map<string,LinkedPreviewGroup>();
 for(const row of rows){const label=previewLabel(row),period=row.after.period?.slice(0,7)??null,key=JSON.stringify([label,period,row.target_type,row.after.direction??'out']);let group=groups.get(key);if(!group){group={key,label,period,target:row.target_type,direction:row.after.direction??'out',rows:[],before:'0.00',after:'0.00'};groups.set(key,group)}group.rows.push(row)}
 for(const group of groups.values()){group.before=group.rows.some(row=>row.before&&previewMoney(row.before.amount)==null)?null:cashSum(group.rows.flatMap(row=>previewMoney(row.before?.amount)!=null?[row.before!.amount!]:[]));group.after=group.rows.filter(row=>row.review_action!=='acknowledge_missing').some(row=>previewMoney(row.after.amount)==null)?null:cashSum(group.rows.flatMap(row=>row.review_action!=='acknowledge_missing'&&previewMoney(row.after.amount)!=null?[row.after.amount!]:[]))}
 return [...groups.values()];
}
export function previewUnmappedLabels(preview:LinkedFinancePreview):CashLabel[]{
 const groups=new Map<string,CashLabel>();
 for(const row of preview.rows){if(row.after.kind!=='unclassified'&&row.after.category_code!=='unclassified'&&row.reason!=='unknown_category')continue;const label=previewLabel(row),direction=row.after.direction??'out',key=JSON.stringify([label,direction]);let group=groups.get(key);if(!group){group={label,direction,count:0,amount:'0.00',source_id:preview.source_id};groups.set(key,group)}group.count++;group.amount=cashSum([group.amount,previewMoney(row.after.amount)??'0.00'])}
 return [...groups.values()];
}
export function previewAccounts(preview:LinkedFinancePreview){return [...new Set(preview.rows.map(row=>String(row.after.source?.original_account??row.after.account??'')).filter(Boolean))]}
