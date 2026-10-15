/** Rows as a CSV for Excel: semicolons, quoted where needed, with a BOM so Cyrillic opens correctly. */
export function csv(rows:string[][]){return '﻿'+rows.map(r=>r.map(v=>/[;"\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v).join(';')).join('\n');}
/** A decimal for Excel in Russian: comma instead of point. */
export const decimal=(v:string|number)=>String(v).replace('.',',');
/** Saves rows as a CSV file in the browser. */
export function download(name:string,rows:string[][]){const url=URL.createObjectURL(new Blob([csv(rows)],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();URL.revokeObjectURL(url);}
