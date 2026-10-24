import {describe,it,expect,vi} from 'vitest';
import {render,screen} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {YandexMarket} from '../features/sales/YandexMarket';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
describe('Yandex summary',()=>{
 it('shows verified quantities and keeps unknown values separate from zero',async()=>{
  const state={updated_at:'2026-10-24T09:00:00Z',enabled:true,error:null};
  vi.mocked(api).mockResolvedValue({connected:true,business_id:'9',account_id:'ym',shops:[{id:11,model:'FBS',name:'Slim Team'}],
   catalog:{...state,offers:2,mapped:1},orders:{...state,period:{since:'2026-09-25',until:'2026-10-24'},orders:3,ordered_units:4,cancelled_units:1},
   stocks:{...state,available:7,unknown_rows:1,reserve_conflicts:1},prices:{...state,priced:1,without_price:1},
   sales:{...state,period:{since:'2026-09-24',until:'2026-10-23'},complete:false,known_net_amount:'800',missing_reports:[{_model:'FBY',_report_month:'2026-10'}],error:'NO_DATA: получена часть отчёта'},
   models:[{model:'FBS',orders:3,ordered_units:4,cancelled_units:1,available:7}],
   products:[{offer_id:'A',name:'Гранола',sku_id:null,available:null,price:null,ordered_units:4,unit_factor_confirmed:false}]});
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><YandexMarket/></QueryClientProvider>);
  expect(await screen.findByRole('heading',{name:'Яндекс Маркет'})).toBeTruthy();
  expect(await screen.findByText(/резерв превышает годный запас/)).toBeTruthy();
  expect(screen.getByText(/только полученная часть/)).toBeTruthy();
  expect(screen.getByText(/единица учёта требует проверки/)).toBeTruthy();
  expect(screen.getByRole('link',{name:'Проверить сопоставление'}).getAttribute('href')).toBe('/tools/marketplace-offers');
 });
});
