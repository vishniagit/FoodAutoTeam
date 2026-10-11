import {fireEvent,render,screen,within} from '@testing-library/react';
import {describe,expect,it} from 'vitest';
import {AdaptiveTable} from '../components/AdaptiveTable';
describe('Adaptive record table',()=>{
 it('keeps fields and actions in one table when switching views',()=>{
 render(<AdaptiveTable aria-label="Заказы"><thead><tr><th>Заказ</th><th>Сумма</th><th>Действия</th></tr></thead><tbody><tr><td>Заказ 42</td><td>12 500 ₽</td><td><button>Открыть заказ</button></td></tr></tbody></AdaptiveTable>);
 const table=screen.getByRole('table',{name:'Заказы'});expect(within(table).getAllByRole('cell').map(cell=>cell.dataset.fieldLabel)).toEqual(['Заказ','Сумма','Действия']);
 const root=table.closest('.adaptive-records');expect(root?.getAttribute('data-layout')).toBe('cards');fireEvent.click(screen.getByRole('button',{name:'Таблица'}));expect(root?.getAttribute('data-layout')).toBe('table');expect(screen.getAllByRole('button',{name:'Открыть заказ'})).toHaveLength(1);fireEvent.click(screen.getByRole('button',{name:'Карточки'}));expect(root?.getAttribute('data-layout')).toBe('cards');
 });
 it('updates labels after filtering without a stale copy',()=>{
 const view=(label:string,text:string)=><AdaptiveTable><thead><tr><th>{label}</th></tr></thead><tbody><tr><td>{text}</td></tr></tbody></AdaptiveTable>;
 const result=render(view('Товар','Первый'));result.rerender(view('Клиент','Второй'));expect(screen.getByRole('cell').dataset.fieldLabel).toBe('Клиент');expect(screen.queryByText('Первый')).toBeNull();
 });
 it('preserves grouped comparison tables',()=>{
 render(<AdaptiveTable><thead><tr><th colSpan={2}>Период</th></tr></thead><tbody><tr><td>Январь</td><td>Февраль</td></tr></tbody></AdaptiveTable>);expect(screen.queryByRole('button',{name:'Карточки'})).toBeNull();expect(screen.getByRole('table').closest('.adaptive-records')?.getAttribute('data-layout')).toBe('table');
 });
});
