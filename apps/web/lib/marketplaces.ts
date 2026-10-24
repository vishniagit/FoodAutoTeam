export const MARKETPLACE_NAMES:Record<string,string>={wb:'Wildberries',ozon:'Ozon',ym:'Яндекс Маркет'};
export type MarketplaceProvider='wb'|'ozon'|'ym';
export const MARKETPLACE_PROVIDERS:MarketplaceProvider[]=['wb','ozon','ym'];
export const marketplaceName=(provider:string)=>MARKETPLACE_NAMES[provider]??provider;
