import {expect,it} from 'vitest';
import {parseParameterPaste,validateParameter,type ParameterRow} from '../features/supply/procurementParameters';
const row:ParameterRow={sku_id:'sku',code:'SYNTH-1',name:'Synthetic product',version:2,supplier_id:null,unit_price:null,production_days:null,delivery_days:null,moq:null,pack_units:null,shelf_life_days:null,safety_days:null,source_ref:null,effective_on:null};
it('keeps zero lead explicit and rejects comments in numerical columns',()=>{
 const parsed=parseParameterPaste('SYNTH-1\tSupplier\t12,50\t0\t2\t10\t5\t180\t7',[row],[{id:'supplier',name:'Supplier'}]);
 expect(parsed[0].errors).toEqual([]);expect(parsed[0].row).toMatchObject({supplier_id:'supplier',unit_price:'12.50',production_days:0,moq:10,version:2});
 expect(parseParameterPaste('SYNTH-1\tSupplier\tcomment\t0\t2\t10\t5\t180\t7',[row],[{id:'supplier',name:'Supplier'}])[0].errors).toContain('Цена, ₽: проверьте значение');
});
it('unknown or repeated identity needs review and blank fields remain unknown',()=>{
 const line='SYNTH-1\t\t\t\t\t\t\t\t';const parsed=parseParameterPaste(line+'\n'+line,[row],[]);
 expect(parsed[0].row?.moq).toBeNull();expect(parsed[1].errors).toContain('Артикул повторяется');
 expect(parseParameterPaste('UNKNOWN\t\t\t\t\t\t\t\t',[row],[])[0].errors).toContain('Артикул не найден однозначно');
 expect(validateParameter({...row,pack_units:1.5})).toContain('Кратность, шт.: проверьте значение');
});
