import {beforeEach,describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {MarketplaceSalesReport} from '../components/MarketplaceSalesReport';
import {MarketplaceOperationsWorkspace} from '../components/MarketplaceOperationsWorkspace';
import {api} from '../lib/api';
import {stockFilters} from '../features/workspace/stockView';
import {salesHref} from '../lib/salesContext';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const user={roles:['head'],permissions:['marketplace_reports.read','marketplace_reports.sync','integrations.write','integrations.read'],role_names:{},demo:true};
const totals={sales_quantity:2,returns_quantity:1,sales_amount:'800',returns_amount:'400',net_quantity:1,net_amount:'400'};
beforeEach(()=>vi.mocked(api).mockReset());

describe('Яндекс Маркет как третья площадка',()=>{
 it('открывает третий отчёт и отправляет загрузку именно в Яндекс',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path==='/marketplace-reports/sync'?{id:'ym-job',since:'2026-10-10',until:'2026-10-10',status:'done',results:{ym:{ok:true}}}:
   {since:'2026-10-10',until:'2026-10-10',sources:['wb','ozon','ym'].map(provider=>({provider,configured:true,next_retry_at:null,report:{provider,since:'2026-10-10',until:'2026-10-10',updated_at:'2026-10-10T12:00:00Z',notes:'По отчёту реализации',operation_count:2,totals,daily:[],products:[]}}))});
  render(<MarketplaceSalesReport user={user} initialPeriod={{since:'2026-10-10',until:'2026-10-10'}}/>);
  fireEvent.click(await screen.findByRole('tab',{name:/Яндекс Маркет/}));
  expect(screen.getByRole('heading',{name:'Яндекс Маркет'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Обновить Яндекс Маркет'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls).toContainEqual(['/marketplace-reports/sync','POST',{since:'2026-10-10',until:'2026-10-10',provider:'ym'}]));
 });
 it('добавляет кабинет к существующим WB/Ozon и показывает результат проверки доступа',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path==='/marketplace-work/yandex/check'?{campaigns:[{id:11,name:'Slim Team',model:'FBS'},{id:12,name:'Slim Team 2',model:'FBY'}]}:{accounts:[{id:'wb',provider:'wb',label:'WB',configured:true,streams:[]},{id:'ozon',provider:'ozon',label:'Ozon',configured:true,streams:[]}],jobs:[]});
  render(<MarketplaceOperationsWorkspace user={user} mode="sources" context={{since:'2026-10-10',until:'2026-10-10',account:'',q:''}} onContext={vi.fn()} onNavigate={vi.fn()}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Обновить список кабинетов'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls).toContainEqual(['/marketplace-work/setup','POST']));
  fireEvent.click(screen.getByRole('button',{name:'Проверить доступ Яндекс Маркета'}));
  expect(await screen.findByText(/Slim Team · FBS, Slim Team 2 · FBY/)).toBeTruthy();
 });
 it('сохраняет Яндекс в фильтре остатков и ссылке между сводкой и отчётом',()=>{
  expect(stockFilters(new URLSearchParams('provider=ym')).provider).toBe('ym');
  expect(salesHref('/sales/report','/sales',new URLSearchParams('from=2026-10-01&to=2026-10-10&provider=ym'))).toContain('provider=ym');
 });
});
