import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {CompetitionImport} from '../features/sales/CompetitionImport';
import {CompetitionHistoryChart} from '../features/sales/CompetitionHistoryChart';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const preview={preview_hash:'a'.repeat(64),rows:[{sheet:'CSV',row:2,name:'Гранола',own_provider:'wb',own_sku:'123',seller:'Конкурент',price:'100.00',observed_at:'2026-10-24T09:00:00Z',status:'ready',errors:[]}],summary:{ready:1,existing:0,duplicate:0,error:0},skipped:0,can_apply:true};
function mount(){const changed=vi.fn();render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><CompetitionImport changed={changed}/></QueryClientProvider>);return changed}
async function upload(){fireEvent.change(screen.getByLabelText('Файл с ценами конкурентов'),{target:{files:[new File(['CSV observations'],'prices.csv',{type:'text/csv'})]}});await waitFor(()=>expect((screen.getByRole('button',{name:'Проверить файл'}) as HTMLButtonElement).disabled).toBe(false));fireEvent.click(screen.getByRole('button',{name:'Проверить файл'}))}
describe('competitor file import',()=>{
 it('previews first and applies only after an explicit upload action',async()=>{
  vi.mocked(api).mockImplementation(async(url)=>url.endsWith('/preview')?preview:{created:1,existing:0});const changed=mount();await upload();
  const button=await screen.findByRole('button',{name:'Загрузить 1 новых наблюдений'});expect(vi.mocked(api).mock.calls.some(call=>call[0].endsWith('/apply'))).toBe(false);
  fireEvent.click(button);expect(await screen.findByText(/Загружено наблюдений: 1/)).toBeTruthy();expect(changed).toHaveBeenCalledOnce();
 });
 it('does not allow saving when the preview has an invalid row',async()=>{
  vi.mocked(api).mockResolvedValue({...preview,can_apply:false,summary:{...preview.summary,error:1,ready:0},rows:[{...preview.rows[0],status:'error',errors:['Наша упаковка: проверьте значение']}]});mount();await upload();
  expect(await screen.findByText('Наша упаковка: проверьте значение')).toBeTruthy();expect(screen.queryByRole('button',{name:/Загрузить .* новых наблюдений/})).toBeNull();
 });
 it('invalidates the preview when the date timezone changes',async()=>{
  vi.mocked(api).mockResolvedValue(preview);mount();await upload();await screen.findByRole('button',{name:'Загрузить 1 новых наблюдений'});
  fireEvent.change(screen.getByLabelText('Часовой пояс дат файла'),{target:{value:'UTC'}});expect(screen.queryByRole('button',{name:'Загрузить 1 новых наблюдений'})).toBeNull();
 });
 it('shows a normalized history chart and waits for two actual observations',()=>{
  const points=[{id:'one',observed_at:'2026-10-23T09:00:00Z',price:'100',own_price:'250',condition:'regular',available:true},{id:'two',observed_at:'2026-10-24T09:00:00Z',price:'90',own_price:null,condition:'loyalty',available:false}];
  const {rerender}=render(<CompetitionHistoryChart points={points.slice(0,1)} ownQuantity="0.5" rivalQuantity="0.25" unit="кг"/>);expect(screen.getByText(/после двух наблюдений/)).toBeTruthy();
  rerender(<CompetitionHistoryChart points={points} ownQuantity="0.5" rivalQuantity="0.25" unit="кг"/>);expect(screen.getByRole('img',{name:'График цены конкурента и нашей цены покупателя за кг'})).toBeTruthy();expect(screen.getByText(/такие наблюдения исключены/)).toBeTruthy();
 });
});
