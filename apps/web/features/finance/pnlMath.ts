import type {PnlReport,PnlRow,PnlTotal} from './pnl';

export const exactInput=(value:string)=>value.replace(/\s/g,'').replace(',','.');
/** Integer kopecks throughout draft arithmetic, including negative corrections. */
export function cents(value:string):bigint|null{
 const text=exactInput(value);if(!/^[+-]?\d{1,16}(?:\.\d{1,2})?$/.test(text))return null;
 const negative=text.startsWith('-'),[whole,fraction='']=text.replace(/^[+-]/,'').split('.');
 const result=BigInt(whole)*100n+BigInt((fraction+'00').slice(0,2));return negative?-result:result;
}
export const fromCents=(value:bigint)=>{const negative=value<0n,abs=negative?-value:value;return (negative?'-':'')+(abs/100n).toString()+'.'+(abs%100n).toString().padStart(2,'0')};

export function draftRow(row:PnlRow):PnlRow{
 const manual=row.custom?{...row.custom,mode:'replace' as const}:row.manual;
 const automatic=row.auto.amount===null?null:cents(row.auto.amount),entered=manual.amount==null?null:cents(manual.amount);
 const value=manual.mode==='auto'?automatic:manual.mode==='replace'?entered:automatic===null||entered===null?null:automatic+entered;
 const basis=row.custom?row.source_proof:row.auto.basis_hash;
 const stale=manual.mode!=='auto'&&!!basis&&manual.source_proof!==basis&&(!!row.manual_stale||manual.source_proof!=null);
 const complete=value!==null&&(manual.mode==='auto'?row.auto.complete:manual.verified&&manual.source_note.trim().length>=3&&!stale&&(manual.mode!=='add'||row.auto.complete));
 return {...row,manual,manual_stale:stale,amount:value===null?null:fromCents(value),complete,status:complete?value===0n?'confirmed_zero':'complete':value===null?'missing':'partial'};
}

/** Membership comes from the server. A newly attached article inherits only its parent's membership. */
export function totalRows(total:PnlTotal,rows:PnlRow[]){
 const codes=new Set(total.row_codes??[]);
 return rows.filter(row=>row.contributing!==false&&(codes.has(row.code)||!!row.parent_code&&codes.has(row.parent_code)));
}
export function draftTotal(total:PnlTotal,rows:PnlRow[],settingsChanged=false,removed=new Set<string>()):PnlTotal{
 // Older/incomplete payloads must never trigger a guessed formula.
 if(!total.row_codes)return total;
 const terms=totalRows(total,rows),known=terms.filter(row=>row.amount!==null&&cents(row.amount)!==null);
 const amount=fromCents(known.reduce((sum,row)=>sum+cents(row.amount!)!*BigInt(row.sign),0n));
 const missing=total.row_codes.filter(code=>!rows.some(row=>row.code===code)&&!removed.has(code));
 const complete=!settingsChanged&&!missing.length&&terms.length>0&&terms.every(row=>row.complete)&&known.length===terms.length;
 return {...total,row_codes:[...terms.map(row=>row.code),...missing],known_count:known.length,draft_amount:amount,amount:complete?amount:null,complete};
}
export function planningTotal(total:PnlTotal,rows:PnlRow[],values:Record<string,string>){
 const terms=totalRows(total,rows),known=terms.filter(row=>values[row.code]?.trim()&&cents(values[row.code])!==null);
 return known.length?fromCents(known.reduce((sum,row)=>sum+cents(values[row.code])!*BigInt(row.sign),0n)):null;
}
export function draftReport(data:PnlReport,rows:PnlRow[],changed:Set<string>,settingsChanged=false):PnlReport{
 const removed=new Set(data.rows.filter(row=>row.custom&&!rows.some(current=>current.code===row.code)).map(row=>row.code));
 return {...data,rows,totals:data.totals.map(total=>settingsChanged||total.row_codes?.some(code=>changed.has(code))||rows.some(row=>changed.has(row.code)&&!!row.parent_code&&total.row_codes?.includes(row.parent_code))?draftTotal(total,rows,settingsChanged,removed):total)};
}
