import {fireEvent,render,screen,within} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import {SalesOverview} from '../components/SalesOverview';
const user={roles:['head'],permissions:['sales.read','sales.write','marketplace_reports.read'],role_names:{},demo:true};
const rows=[{sku_id:'1',name:'Первый товар',code:'ABC',price:'100.00',cover_days:2,drr_pct:12,stock_risk:true,drr_exceeded_3_days:false},{sku_id:'2',name:'Второй товар',code:'DEF',price:'200.00',cover_days:null,drr_pct:null,stock_risk:false,drr_exceeded_3_days:false}];
describe('Показатели продаж',()=>{
 it('фильтрует риск и поиск, не подменяет недоступные показатели нулём',()=>{
  render(<SalesOverview rows={rows} user={user} loading={false} busy={false} onAdd={vi.fn()} onPrice={vi.fn()} onRefresh={vi.fn()}/>);
  const table=screen.getByRole('table');
  expect(within(table).getAllByRole('row')).toHaveLength(3);
  expect(screen.queryByRole('img',{name:/Второй товар: 0/})).toBeNull();
  fireEvent.change(screen.getByRole('combobox',{name:'Фильтр показателей продаж'}),{target:{value:'stock'}});
  expect(within(table).queryByText('Второй товар')).toBeNull();
  fireEvent.change(screen.getByRole('searchbox',{name:'Поиск товара в продажах'}),{target:{value:'DEF'}});
  expect(screen.getByText(/Товары не найдены/)).toBeTruthy();
  expect(screen.getByRole('link',{name:/Отчёт по продажам WB и Ozon/}).getAttribute('href')).toBe('/reports/marketplaces');
 });
});
