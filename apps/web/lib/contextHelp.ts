import {pageRegistry} from './navigation/registry';
import {retainedTools} from './retainedTools';
import type {KnowledgeLink} from './knowledgeLinks';
import {contextHelpEntries} from './contextHelpContent';

export type HelpContext={
 value?:string|number|null;unit?:'money'|'number'|'percent';currency?:string;precision?:2|6;
 since?:string;until?:string;source?:string;provider?:string;complete?:boolean;
 calculation?:string;warnings?:readonly string[];rounding?:boolean;
};
export type HelpDefinition={title:string;description:string;formula?:string;caveat:string;knowledge:KnowledgeLink};
export const contextHelpRegistry={...contextHelpEntries} satisfies Record<string,HelpDefinition>;
export type HelpId=keyof typeof contextHelpRegistry;
export type HelpReference={id:HelpId;context?:HelpContext};

/** Read metadata from the response already used by the screen; never infer dates from the picker. */
export function responseHelpContext(response:unknown):HelpContext{
 if(!response||typeof response!=='object'||Array.isArray(response))return {};
 const data=response as Record<string,unknown>,context:HelpContext={};
 for(const key of ['since','until'] as const)if(typeof data[key]==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(data[key]))context[key]=data[key];
 if(typeof data.complete==='boolean')context.complete=data.complete;
 if(typeof data.source==='string')context.source=data.source;
 if(typeof data.provider==='string')context.provider=data.provider;
 if(typeof data.currency==='string')context.currency=data.currency;
 return context;
}

/** IDs describe a specific source or block; titles are never used to look up a metric. */
export function resolveHelp(reference:HelpReference){
 const definition:HelpDefinition=contextHelpRegistry[reference.id],context=reference.context;
 return {...definition,context};
}
export function helpMoney(value:string|number|null|undefined,currency='RUB',precision:2|6=2){
 if(value==null||String(value).trim()===''||!Number.isFinite(Number(value)))return 'неизвестно';
 if(currency==='RUB'&&typeof value==='string'&&new RegExp('^-?\\d+(\\.\\d{1,'+precision+'})?$').test(value)){
  const negative=value.startsWith('-'),[whole,fraction='']=value.replace(/^-/,'').split('.');
  return (negative?'−':'')+new Intl.NumberFormat('ru-RU').format(BigInt(whole))+','+fraction.padEnd(2,'0')+'\u00a0₽';
 }
 return new Intl.NumberFormat('ru-RU',{style:'currency',currency,minimumFractionDigits:2,maximumFractionDigits:precision}).format(Number(value));
}
export function helpValue(context:HelpContext){
 if(context.value==null||String(context.value).trim()===''||!Number.isFinite(Number(context.value)))return 'неизвестно';
 return context.unit==='money'?helpMoney(context.value,context.currency,context.precision):new Intl.NumberFormat('ru-RU',{maximumFractionDigits:4}).format(Number(context.value))+(context.unit==='percent'?' %':'');
}

/** The page registry already owns the explicit article target and purpose for every route. */
export function pageHelp(path:string):HelpDefinition|undefined{
 const pathname=path.split('?')[0];
 const page=pageRegistry.find(page=>page.href===path)??pageRegistry.find(page=>page.href===pathname);
 if(page)return {title:page.label,description:page.guide.purpose,formula:page.guide.steps.join(' → '),caveat:'Показаны только доступные вашей роли данные. Период и фильтры относятся к текущему экрану.',knowledge:page.knowledge};
 const tool=retainedTools.find(tool=>'/tools/'+tool.id===pathname);
 if(tool)return {title:tool.label,description:'Инструмент раздела «'+tool.spaceLabel+'». Результаты относятся к выбранному объекту и сохранённым источникам.',knowledge:{code:'guide-settings',section:'tools'},caveat:'Доступность операций и данных определяется правами вашей роли. Открытие справки не выполняет операции инструмента.'};
 // Product tabs have a dynamic SKU in the route and stable tab keys.
 const tab=pathname.match(/^\/products\/[^/]+(?:\/(data|sales|economics|content|stock|supply|channels|documents|history))?$/);
 if(tab)return {title:tab[1]?({data:'Данные товара',sales:'Продажи товара',economics:'Экономика товара',content:'Контент товара',stock:'Остатки товара',supply:'Поставки товара',channels:'Связи с площадками',documents:'Документы товара',history:'История товара'}[tab[1]]??'Товар'):'Карточка товара',description:'Данные выбранного товара и связанных предложений площадок. Вкладка сохраняет контекст товара.',knowledge:{code:'guide-products',section:tab[1]==='documents'?'documents':tab[1]==='channels'||tab[1]==='data'?'mapping':'catalog'},caveat:'Непривязанные предложения и неполные источники могут менять состав показателей. Доступ к финансовым данным зависит от роли.'};
}
