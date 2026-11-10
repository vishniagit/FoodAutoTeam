import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {UnitCostRowEditor,type UnitCostFileRow} from '../features/finance/UnitCostRowEditor';

const row:UnitCostFileRow={line:5,code:'ABC-001',name:'Synthetic product',status:'active',cost:null,source_cost:'100',
 source_code:'ABC-001',cost_cell:'T5',cost_basis:'purchase_component',purchase_price:'100'};
it('keeps purchase price separate while the SKU code is corrected for review',()=>{
 const save=vi.fn();render(<UnitCostRowEditor row={row} existing onSave={save} onRemove={vi.fn()} onClose={vi.fn()}/>);
 const field=screen.getByLabelText('Закупочная цена, ₽') as HTMLInputElement;
 expect(field.disabled).toBe(true);expect(field.value).toBe('100');
 expect(screen.getByText(/только компонент стоимости/)).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Код SKU'),{target:{value:'ABC-002'}});
 fireEvent.click(screen.getByRole('button',{name:'Сохранить код для сверки'}));
 expect(save).toHaveBeenCalledWith(expect.objectContaining({code:'ABC-002',cost:null,cost_basis:'purchase_component',purchase_price:'100'}));
});
it('restoring the source never promotes its purchase component to a full cost',()=>{
 const save=vi.fn();render(<UnitCostRowEditor row={{...row,code:'ABC-002'}} existing onSave={save} onRemove={vi.fn()} onClose={vi.fn()}/>);
 fireEvent.click(screen.getByRole('button',{name:'Вернуть из источника'}));
 expect(save).toHaveBeenCalledWith(expect.objectContaining({code:'ABC-001',cost:null,cost_basis:'purchase_component',purchase_price:'100'}),true);
});
