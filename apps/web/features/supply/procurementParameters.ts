export const parameterColumns=['unit_price','production_days','delivery_days','moq','pack_units','shelf_life_days','safety_days'] as const;
export type ParameterKey=typeof parameterColumns[number];
export type ParameterRow={sku_id:string;code:string;name:string;version:number;supplier_id:string|null;unit_price:string|null;production_days:number|null;delivery_days:number|null;moq:number|null;pack_units:number|null;shelf_life_days:number|null;safety_days:number|null;source_ref:string|null;effective_on:string|null};
export const parameterLabels:Record<ParameterKey,string>={unit_price:'Цена, ₽',production_days:'Производство, дн.',delivery_days:'Доставка, дн.',moq:'MOQ, шт.',pack_units:'Кратность, шт.',shelf_life_days:'Годность, дн.',safety_days:'Страховой запас, дн.'};
export function validateParameter(row:ParameterRow){
 const errors:string[]=[];
 for(const key of parameterColumns){const value=row[key];if(value==null)continue;const numeric=Number(value),zero=key==='production_days'||key==='delivery_days'||key==='safety_days';
  const max=key==='unit_price'?999999999999:key==='moq'||key==='pack_units'?10000000:key==='shelf_life_days'?3650:365;
  if(!Number.isFinite(numeric)||numeric<(zero?0:1e-6)||numeric>max||(key!=='unit_price'&&!Number.isInteger(numeric)))errors.push(parameterLabels[key]+': проверьте значение');
 }
 return errors;
}
/** Paste proposes edits only. Unknown identities and text in numeric columns stay errors. */
export function parseParameterPaste(text:string,products:ParameterRow[],suppliers:{id:string;name:string}[]){
 const lines=text.replace(/\r/g,'').split('\n').filter(line=>line.trim());
 const seen=new Set<string>();return lines.map((line,index)=>{
  const cells=line.split('\t').map(cell=>cell.trim()),errors:string[]=[];
  const matches=products.filter(p=>p.code===cells[0]);const base=matches.length===1?matches[0]:null;
  if(!base)errors.push('Артикул не найден однозначно');
  if(seen.has(cells[0]))errors.push('Артикул повторяется');seen.add(cells[0]);
  if(cells.length!==9)errors.push('Ожидается 9 колонок');
  const matchesSupplier=suppliers.filter(s=>s.id===cells[1]||s.name.toLocaleLowerCase('ru')===cells[1]?.toLocaleLowerCase('ru'));
  if(cells[1]&&matchesSupplier.length!==1)errors.push('Поставщик не найден однозначно');
  const values=Object.fromEntries(parameterColumns.map((key,i)=>[key,cells[i+2]?key==='unit_price'?cells[i+2].replace(',','.'):Number(cells[i+2].replace(',','.')):null]));
  const row=base?{...base,...values,supplier_id:matchesSupplier[0]?.id??null} as ParameterRow:null;
  if(row)errors.push(...validateParameter(row));
  return {line:index+1,code:cells[0],row,errors};
 });
}
