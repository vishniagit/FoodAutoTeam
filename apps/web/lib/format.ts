const minus=(text:string)=>text.replace(/^-/,'−');
export const number=(value:number|string|null|undefined)=>value==null?'—':minus(new Intl.NumberFormat('ru-RU',{maximumFractionDigits:1}).format(Number(value)));
export const money=(value:number|string|null|undefined)=>value==null?'—':minus(new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:0}).format(Number(value)));
export const percent=(value:number|string|null|undefined)=>value==null?'—':number(value)+' %';
export const timestamp=(value:string|null|undefined)=>value?new Date(/[Zz]|[+-]\d\d:\d\d$/.test(value)?value:value+'Z').toLocaleString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'Ещё не загружено';

/** Axis ticks for money and large counts: 1,2 млн · 600 тыс · 480. */
export function compact(v:number){return Math.abs(v)>=1e6?number(v/1e6)+' млн':Math.abs(v)>=1e3?number(Math.round(v/1e3))+' тыс':String(v);}

const isoDay=(day:string)=>/^\d{4}-\d{2}-\d{2}$/.test(day)&&!Number.isNaN(new Date(day+'T00:00:00Z').getTime());
/** «1–31 октября 2026», «27 сентября — 26 октября 2026». Unknown input is joined as is. */
export function dayRange(since:string,until:string){if(!isoDay(since)||!isoDay(until))return since+' — '+until;return new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).formatRange(new Date(since+'T00:00:00Z'),new Date(until+'T00:00:00Z')).replace(/\s?г\.$/,'')}
