import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {LotCosts} from '../features/finance/LotCosts';
import {SplitHistory} from '../features/finance/LotSplit';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['finance.read','finance.write']})}));
const basis={receipt_id:'r',receipt_version:2,lot:'LOT-1',order_id:'o',order_version:3,sku_id:'sku',sku_code:'SKU-1',sku_name:'Печенье',supplier_name:'Поставщик',received:10,defective:1,unit_purchase_cost:'20.00',existing_cost_id:'cost'};
const cost={id:'cost',receipt_id:'r',effective_on:'2026-10-17',base_cost_source:'Счёт 118',charges:[],note:'',status:'finalized',version:2,total_cost:'200',unit_cost:'20',basis_current:false,basis,calculation:{purchase_cost:'200',additional_cost:'0',total_cost:'200',unit_cost_rounded:'20'}};
const result={totals:{purchase_cost:'200',additional_cost:'10',total_cost:'210'},charges:[],lots:[{receipt_id:'r',purchase_cost:'200',additional_cost:'10',total_cost:'210',unit_calculation:{unit_cost_rounded:'21'}}]};
let current=true;
function show(child:React.ReactNode){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}>{child}</QueryClientProvider>)}
beforeEach(()=>{current=true;vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(path)=>{
 if(path==='/lot-costs/options')return [basis];if(path==='/lot-costs')return [cost];if(path.endsWith('/history'))return [{version:2,actor:'Пользователь',created_at:'2026-10-17T10:00:00Z',snapshot:cost}];
 if(path.startsWith('/lot-allocations?'))return {items:[{id:'allocation',effective_on:'2026-10-17',receipt_count:2,charge_count:1,totals:{additional_cost:'10'}}]};
 return {id:'allocation',effective_on:'2026-10-17',base_cost_source:'Счёт 118',bases:[basis],result,basis_current:{all_current:current}};
 })});
describe('lot cost working states',()=>{
 it('keeps a finalized stale snapshot visible, without edit or finalize actions, and loads its history',async()=>{
  show(<LotCosts/>);await screen.findByText('База изменилась');expect(screen.queryByRole('button',{name:'Изменить'})).toBeNull();expect(screen.queryByRole('button',{name:'Зафиксировать'})).toBeNull();fireEvent.change(screen.getByRole('combobox',{name:'Состояние'}),{target:{value:'stale'}});fireEvent.click(screen.getByRole('button',{name:'История'}));const dialog=await screen.findByRole('dialog',{name:'История себестоимости'});await within(dialog).findByText('Версия 2');expect(vi.mocked(api).mock.calls.some(call=>call[0]==='/lot-costs/cost/history')).toBe(true);
 });
 it('reopens persisted allocations and skips existing independent costs instead of overwriting them',async()=>{
  show(<SplitHistory write/>);fireEvent.click(await screen.findByRole('button',{name:'Открыть счёт'}));const dialog=await screen.findByRole('dialog');fireEvent.click(await within(dialog).findByRole('button',{name:'Внести доли в черновики'}));await within(dialog).findByText(/Расчёт уже существует: LOT-1/);expect(vi.mocked(api).mock.calls.some(call=>call[1]==='POST')).toBe(false);
 });
 it('keeps a saved split read-only after receiving basis changes',async()=>{
  current=false;show(<SplitHistory write/>);fireEvent.click(await screen.findByRole('button',{name:'Открыть счёт'}));const dialog=await screen.findByRole('dialog');await within(dialog).findByText(/База партий изменилась/);expect(within(dialog).queryByRole('button',{name:'Внести доли в черновики'})).toBeNull();
 });
});
