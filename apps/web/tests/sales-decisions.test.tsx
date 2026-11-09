import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {SalesDecisions} from '../features/sales/SalesDecisions';
import type {DecisionOffer,SalesDecision} from '../features/sales/salesDecisions';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['sales.read','sales.write','finance.read']})}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('from=2026-10-01&to=2026-10-07'),usePathname:()=>'/sales/actions',useRouter:()=>({push:vi.fn()})}));
const observation={revenue:'1000',returns_amount:'100',units:10,returns:1,net_revenue:'900',net_units:9,ad_spend:'300.35',ad_orders:0,drr:'33.4',sales_complete:true,ads_complete:true,average_sale_price:'100'};
const offer:DecisionOffer={offer_id:'offer-1',sku_id:'sku-1',code:'TEST',name:'Товар для решения',provider:'wb',account:'Основной кабинет',external_sku:'123',factor:2,
 observation,stock:0,stock_fresh:true,gaps:[],source_hash:'f'.repeat(64),can_create:true,suggestions:[{kind:'ads',label:'Проверить рекламу',reason:'Нет рекламных заказов',priority:2}]};
const action:SalesDecision={id:'action-1',revision:1,status:'proposed',kind:'ads',offer_id:offer.offer_id,sku_id:'sku-1',name:offer.name,code:offer.code,account:offer.account,
 provider:'wb',external_sku:'123',since:'2026-10-01',until:'2026-10-07',due_on:'2026-11-05',note:'Проверить кампанию',task_id:'task-1',expected_profit_delta:'100',baseline:{offer_id:offer.offer_id,sku_id:'sku-1',factor:2,observation},implemented_on:null,can_write:true,history:[{revision:1,status:'proposed',note:'Проверить кампанию',source_ref:null,created_at:'2026-11-03'}],result:null};
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><SalesDecisions/></QueryClientProvider>)}
let current=action;
beforeEach(()=>{
 current=action;
 vi.mocked(api).mockImplementation(async(path,method)=>{
  if(path.startsWith('/v2/sales/decisions?'))return {since:'2026-10-01',until:'2026-10-07',items:[offer,{...offer,offer_id:'offer-2',account:'Второй кабинет',factor:1}],can_finance:true};
  if(path.startsWith('/v2/sales/decisions/actions?'))return {items:[current],has_more:false};
  if(path==='/v2/sales/decisions/actions/action-1'&&method!=='POST')return current;
  if(path==='/v2/sales/decisions/actions'&&method==='POST')return action;
  throw new Error(path);
 });
});
afterEach(()=>vi.mocked(api).mockReset());

it('keeps separate accounts, packaging and exact observations visible',async()=>{
 mount();const region=within(await screen.findByRole('region',{name:'Предложения для решений'}));
 expect(region.getByText(/Основной кабинет/)).toBeTruthy();expect(region.getByText(/Второй кабинет/)).toBeTruthy();
 expect(region.getAllByText('Нет рекламных заказов')).toHaveLength(2);
 expect(region.getAllByRole('button',{name:'Запланировать решение'})).toHaveLength(2);
});

it('sends the reviewed offer and source hash with the employee plan',async()=>{
 let saved:unknown;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path.startsWith('/v2/sales/decisions?'))return {since:'2026-10-01',until:'2026-10-07',items:[offer],can_finance:false};
  if(path.startsWith('/v2/sales/decisions/actions?'))return {items:[],has_more:false};
  if(path==='/v2/sales/decisions/actions'&&method==='POST'){saved=body;return action}
  if(path.endsWith('/action-1'))return action;
  throw new Error(path);
 });
 mount();fireEvent.click(await screen.findByRole('button',{name:'Запланировать решение'}));
 const dialog=within(await screen.findByRole('dialog'));
 fireEvent.change(dialog.getByLabelText('Что сделать'),{target:{value:'Проверить ставки и места показов'}});
 fireEvent.change(dialog.getByLabelText('Ожидаемое изменение прибыли за такой же период, ₽'),{target:{value:'150.25'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить решение и задачу'}));
 await waitFor(()=>expect(saved).toMatchObject({offer_id:'offer-1',source_hash:'f'.repeat(64),kind:'ads',expected_profit_delta:'150.25',since:'2026-10-01',until:'2026-10-07'}));
 expect((saved as {request_key:string}).request_key).toMatch(/^[a-f0-9-]{36}$/);
});

it('preserves the decision draft when the baseline changed',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path==='/v2/sales/decisions/actions'&&method==='POST')throw Object.assign(new Error('Источники изменились'),{status:409});
  return original(path,method,body);
 });
 mount();fireEvent.click((await screen.findAllByRole('button',{name:'Запланировать решение'}))[0]);
 const dialog=within(await screen.findByRole('dialog'));
 fireEvent.change(dialog.getByLabelText('Что сделать'),{target:{value:'Сохранить этот текст при конфликте'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить решение и задачу'}));
 await dialog.findByText('Источники изменились');
 expect((dialog.getByLabelText('Что сделать') as HTMLTextAreaElement).value).toBe('Сохранить этот текст при конфликте');
 expect(dialog.getByRole('link',{name:'Просмотреть актуальные данные'})).toBeTruthy();
});

it('stops a second create after an uncertain response',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path==='/v2/sales/decisions/actions'&&method==='POST')throw new Error('Связь потеряна');
  return original(path,method,body);
 });
 mount();fireEvent.click((await screen.findAllByRole('button',{name:'Запланировать решение'}))[0]);
 const dialog=within(await screen.findByRole('dialog'));
 fireEvent.change(dialog.getByLabelText('Что сделать'),{target:{value:'Проверить результат в реестре'}});
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить решение и задачу'}));
 await dialog.findByText(/Сервер мог сохранить запись/);
 fireEvent.click(dialog.getByRole('button',{name:'Сохранить решение и задачу'}));
 expect(vi.mocked(api).mock.calls.filter(([path,method])=>path==='/v2/sales/decisions/actions'&&method==='POST')).toHaveLength(1);
});

it('does not offer evaluation before the observation window is complete',async()=>{
 current={...action,status:'implemented',revision:2,implemented_on:'2026-11-03',assessment:{since:'2026-11-04',until:'2026-11-10',ready:false,reason:'Дождитесь завершения периода наблюдения'}};
 mount();fireEvent.click(screen.getByRole('button',{name:'Решения и результаты'}));
 fireEvent.click(await screen.findByRole('button',{name:'Открыть решение'}));
 const dialog=within(await screen.findByRole('dialog'));
 await dialog.findByText('Дождитесь завершения периода наблюдения');
 expect(dialog.queryByRole('button',{name:'Сохранить оценку результата'})).toBeNull();
});

it('saves only the exact assessment revision and preview selected by the user',async()=>{
 let saved:unknown;
 current={...action,status:'implemented',revision:2,implemented_on:'2026-10-08',assessment:{since:'2026-10-09',until:'2026-10-15',ready:true,reason:null,preview_hash:'a'.repeat(64),after:action.baseline,delta:{net_revenue:'100',ad_spend:'-50'}}};
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path.endsWith('/events')){saved=body;return {...current,status:'evaluated'}}
  return original(path,method,body);
 });
 mount();fireEvent.click(screen.getByRole('button',{name:'Решения и результаты'}));
 fireEvent.click(await screen.findByRole('button',{name:'Открыть решение'}));
 const dialog=within(await screen.findByRole('dialog'));
 fireEvent.click(await dialog.findByRole('button',{name:'Сохранить оценку результата'}));
 fireEvent.change(dialog.getByLabelText('Основание действия'),{target:{value:'Сверка кампании'}});
 fireEvent.change(dialog.getByLabelText('Результат или причина'),{target:{value:'Продажи выросли, изменился спрос'}});
 fireEvent.click(dialog.getByRole('button',{name:'Записать результат'}));
 await waitFor(()=>expect(saved).toMatchObject({revision:2,action:'evaluate',preview_hash:'a'.repeat(64),source_ref:'Сверка кампании'}));
});
