export type OpexEntry={id:string;day:string;amount:string;category:string;note:string;version:number;created_by:string};
export type OpexReport={since:string;until:string;count:number;total:string;months:number;monthly_average:string;categories:{category:string;amount:string;count:number}[];suggestions:string[];items:OpexEntry[];pagination:{offset:number;limit:number;total:number;has_more:boolean}};
export function opexAmount(value:string){
 const normalized=value.trim().replace(',','.');
 if(!/^\d{1,16}(\.\d{1,2})?$/.test(normalized))throw new Error('Укажите положительную сумму, не более двух знаков после запятой.');
 const [whole,fraction='']=normalized.split('.'),cents=BigInt(whole+fraction.padEnd(2,'0'));
 if(cents<=0n)throw new Error('Укажите положительную сумму, не более двух знаков после запятой.');
 return BigInt(whole).toString()+'.'+fraction.padEnd(2,'0');
}
/** Format decimal strings without converting money to a binary floating point number. */
export function opexMoney(value:string){
 const negative=value.startsWith('-'),[whole,fraction='']=value.replace(/^-/, '').split('.');
 return (negative?'−':'')+new Intl.NumberFormat('ru-RU').format(BigInt(whole))+','+fraction.padEnd(2,'0').slice(0,2)+'\u00a0₽';
}
