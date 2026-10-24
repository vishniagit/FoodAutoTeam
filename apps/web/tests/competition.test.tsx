import {render,screen,fireEvent,within} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Competition} from '../features/sales/Competition';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const row=(provider:string)=>({offer_id:provider,provider,sku_id:null,name:'Гранола '+provider,external_sku:provider,current_price:'500',captured_at:'2026-10-24T10:00:00Z',fresh:true,source_error:null,benchmark:{kind:provider==='ym'?'ym_recommendation':provider==='ozon'?'ozon_index':'manual',label:provider==='ozon'?'Собственная цена на другой площадке':'Ориентир '+provider,price:provider==='wb'?null:'450',basis:provider==='ym'?'seller':'buyer',status:null,source_scope:provider==='ozon'?'own':'market_assessment'},watches:[],comparisons:[],suggestion:null,state:provider==='ym'?'below_floor':'reference_only',floor:provider==='ym'?{price:'470',source_note:'Расходы проверены',version:1}:null});
function renderPage(can_write=true){
 vi.mocked(api).mockResolvedValue({items:['wb','ozon','ym'].map(row),summary:{offers:3,with_benchmark:2,watches:0,fresh_observations:0},can_write,can_finance:true,can_floor:true,can_refresh:true,max_age_hours:48});
 return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Competition/></QueryClientProvider>);
}
describe('common competitive pricing',()=>{
 it('shows all marketplaces and filters by listing platform',async()=>{
  renderPage();await screen.findByText('Гранола wb');expect(screen.getByText('Гранола ozon')).toBeTruthy();expect(screen.getByText('Гранола ym')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Площадка'),{target:{value:'ym'}});
  expect(screen.queryByText('Гранола wb')).toBeNull();expect(screen.getByText('Гранола ym')).toBeTruthy();expect(screen.getByText('Ориентир ниже допустимой цены')).toBeTruthy();
 });
 it('labels Ozon own price as own and separates seller from buyer',async()=>{
  renderPage();const cell=await screen.findByText('Гранола ozon');fireEvent.click(within(cell.closest('tr')!).getByRole('button',{name:'Сравнить'}));
  const dialog=screen.getByRole('dialog');expect(within(dialog).getByRole('heading',{name:'Собственная цена на другой площадке'})).toBeTruthy();expect(within(dialog).getByText(/Дата проверки внешнего предложения/)).toBeTruthy();
 });
 it('requires explicit pack quantities and region when adding a competitor',async()=>{
  renderPage();const cell=await screen.findByText('Гранола wb');fireEvent.click(within(cell.closest('tr')!).getByRole('button',{name:'Сравнить'}));
  fireEvent.click(screen.getByRole('button',{name:'Добавить конкурента'}));expect(screen.getByLabelText('Регион сравнения').hasAttribute('required')).toBe(true);
  expect(screen.getByLabelText('Количество в нашей упаковке').getAttribute('value')).toBe('');
 });
 it('keeps observations read only for a viewer',async()=>{
  renderPage(false);const cell=await screen.findByText('Гранола wb');fireEvent.click(within(cell.closest('tr')!).getByRole('button',{name:'Сравнить'}));expect(screen.queryByRole('button',{name:'Добавить конкурента'})).toBeNull();
 });
});
