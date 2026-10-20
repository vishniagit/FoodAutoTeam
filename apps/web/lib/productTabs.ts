/** Six workspaces; old deep links retain their section and catalog context. */
export const PRODUCT_TABS=[['','Обзор'],['data','Данные'],['sales','Продажи'],['stock','Запас'],['content','Контент'],['documents','Документы']] as const;
const sections:Record<string,{tab:string;section:string}>={channels:{tab:'data',section:'channels'},history:{tab:'data',section:'history'},economics:{tab:'sales',section:'economics'},supply:{tab:'stock',section:'supply'}};
export function productTabTarget(tab:string){return sections[tab]??{tab,section:''}}
