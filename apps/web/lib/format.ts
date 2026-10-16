export const number=(value:number|string|null|undefined)=>value==null?'—':new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(Number(value));
export const money=(value:number|string|null|undefined)=>value==null?'—':new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:0}).format(Number(value));
export const percent=(value:number|string|null|undefined)=>value==null?'—':number(value)+' %';
export const timestamp=(value:string|null|undefined)=>value?new Date(/[Zz]|[+-]\d\d:\d\d$/.test(value)?value:value+'Z').toLocaleString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'Ещё не загружено';

/** Axis ticks for money and large counts: 1,2 млн · 600 тыс · 480. */
export function compact(v:number){return Math.abs(v)>=1e6?number(v/1e6)+' млн':Math.abs(v)>=1e3?number(Math.round(v/1e3))+' тыс':String(v);}
