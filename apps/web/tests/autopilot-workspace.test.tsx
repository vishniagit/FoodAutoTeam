import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Autopilot} from '../features/autopilot/Autopilot';
import {api} from '../lib/api';

const session=vi.hoisted(()=>({permissions:['autopilot.read','automation.write','finance.read','finance.write']}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
const page={offset:0,limit:25,total:1,has_more:false};
const product={sku_id:'p',name:'Гранола',code:'G',provider:'wb',account_id:'a',external_sku:'42',economics:null,stock:null,price_reasons:['mapping_unconfirmed','economics_unconfirmed'],supply_reasons:['stock_unknown']};
const summary={control:{version:3,paused:false,daily_budget:'10000'},policies:[],counts:{blocked:1},capabilities:[{kind:'price',label:'Цены',provider:'wb',external:true,enabled:false}],can_configure:true,shadow_days:7};
let current:typeof summary;
let actions:unknown[];
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Autopilot/></QueryClientProvider>)}
beforeEach(()=>{
 current=structuredClone(summary);actions=[];session.permissions=['autopilot.read','automation.write','finance.read','finance.write'];
 vi.mocked(api).mockImplementation(async(url,method)=>{
  if(method&&method!=='GET')return {};
  if(url==='/v2/autopilot/status')return current;
  if(url.startsWith('/v2/autopilot/readiness?'))return {items:[product],pagination:page};
  if(url.startsWith('/v2/autopilot/actions?'))return {items:actions,pagination:{...page,total:actions.length}};
  throw Error('Unexpected '+url);
 });
});
afterEach(()=>{cleanup();vi.resetAllMocks()});

describe('operating autopilot',()=>{
 it('shows the unmapped assortment and never enables rules or executes on mount',async()=>{
  mount();await screen.findByText('Гранола');
  expect(screen.getAllByText(/Подтвердите сопоставление товара/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/остаток неизвестен/i).length).toBeGreaterThan(0);
  expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
 it('pauses new work with the observed control version',async()=>{
  mount();fireEvent.click(await screen.findByRole('button',{name:'Остановить новые действия'}));
  await waitFor(()=>expect(api).toHaveBeenCalledWith('/v2/autopilot/pause','POST',{version:3,paused:true}));
 });
 it('starts new rules in observation over the whole assortment with exact decimal strings',async()=>{
  mount();await screen.findByText('Гранола');
  fireEvent.click(screen.getByText('Правила и бюджеты'));
  expect((screen.getByLabelText('Режим') as HTMLSelectElement).value).toBe('observe');
  fireEvent.click(screen.getByRole('button',{name:'Сохранить правило'}));
  await waitFor(()=>{
   const call=vi.mocked(api).mock.calls.find(([url,method])=>url==='/v2/autopilot/policies/price/wb'&&method==='PUT');
   expect(call).toBeTruthy();
   expect(call?.[2]).toMatchObject({version:0,mode:'observe',settings:{sku_ids:[],account_ids:[],min_margin_pct:'15',max_step_pct:'5'}});
  });
 });
 it('requires explicit values for every expense and preserves a draft after a version conflict',async()=>{
  vi.mocked(api).mockImplementation(async(url,method)=>{
   if(method==='PUT')throw Object.assign(new Error('Экономика изменилась'),{status:409});
   if(url==='/v2/autopilot/status')return current;
   if(url.startsWith('/v2/autopilot/readiness?'))return {items:[product],pagination:page};
   return {items:[],pagination:page};
  });
  mount();fireEvent.click(await screen.findByRole('button',{name:'Подтвердить экономику'}));
  for(const name of ['Себестоимость внутренней единицы, ₽','Логистика продажи упаковки, ₽','Хранение упаковки, ₽','Комиссии, %','Реклама, %','Резерв возвратов, %','Налоги, %']){
   const input=screen.getByLabelText(name) as HTMLInputElement;expect(input.value).toBe('');
   fireEvent.change(input,{target:{value:'0'}});
  }
  fireEvent.change(screen.getByLabelText('Себестоимость внутренней единицы, ₽'),{target:{value:'12.34'}});
  fireEvent.change(screen.getByLabelText('Действует с'),{target:{value:'2026-10-19'}});
  fireEvent.change(screen.getByLabelText('Действует до'),{target:{value:'2026-11-19'}});
  fireEvent.change(screen.getByLabelText('Основание всех значений'),{target:{value:'Сверенные документы'}});
  fireEvent.click(screen.getByRole('button',{name:'Подтвердить экономику'}));
  await screen.findAllByText('Экономика изменилась');
  expect((screen.getByLabelText('Себестоимость внутренней единицы, ₽') as HTMLInputElement).value).toBe('12.34');
 });
 it('does not offer repeat submission for an uncertain external result',async()=>{
  const action={id:'a1',kind:'price',provider:'wb',title:'Изменить цену',status:'uncertain',reason:'external_result_not_yet_verified',version:4,created_at:'2026-10-19T00:00:00Z',submitted_at:'2026-10-19T00:00:00Z',payload:{before:'100',price:'110'},result:{}};
  actions=[action];
  vi.mocked(api).mockImplementation(async(url)=>{
   if(url==='/v2/autopilot/status')return current;
   if(url.startsWith('/v2/autopilot/readiness?'))return {items:[product],pagination:page};
   if(url==='/v2/autopilot/actions/a1')return action;
   return {items:actions,pagination:page};
  });
  mount();fireEvent.click(await screen.findByRole('button',{name:'Открыть решение'}));
  await screen.findByText('Цена: 100 → 110 ₽');
  expect(screen.queryByRole('button',{name:'Повторить после исправления'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Согласовать выполнение'})).toBeNull();
 });
 it('keeps observation available without configuration permissions',async()=>{
  current.can_configure=false;session.permissions=['autopilot.read'];mount();await screen.findByText('Гранола');
  expect(screen.queryByRole('button',{name:'Остановить новые действия'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Подтвердить экономику'})).toBeNull();
  expect(screen.queryByText('Правила и бюджеты')).toBeNull();
 });
});

it('asks for twenty readiness rows and offers a single useful zero-action state',async()=>{current.counts={blocked:0};mount();await screen.findByText('Гранола');expect(api).toHaveBeenCalledWith('/v2/autopilot/readiness?offset=0&limit=20');expect(document.querySelector('[data-ui=kpi-row]')).toBeNull();expect(screen.getByText('Автоматических действий пока нет')).toBeTruthy();expect(screen.getByRole('button',{name:'Настроить правило'})).toBeTruthy();expect(document.querySelectorAll('select:not(.fat-select select)')).toHaveLength(0);expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);});

it('shows twenty marketplace positions even when the API expands each catalog product into multiple rows',async()=>{
 vi.mocked(api).mockImplementation(async url=>{if(url==='/v2/autopilot/status')return current;if(url.startsWith('/v2/autopilot/readiness?')){const offset=Number(new URL('http://test'+url).searchParams.get('offset'));return {items:Array.from({length:40},(_,i)=>({...product,sku_id:String(offset*2+i),name:'Позиция '+(offset*2+i)})),pagination:{offset,limit:20,total:80,has_more:true}}}return {items:[],pagination:{...page,total:0}}});
 mount();await screen.findByText('Позиция 0');const region=screen.getByRole('region',{name:'Готовность ассортимента'});expect(region.querySelectorAll('tbody tr')).toHaveLength(20);
 const pager=screen.getByRole('navigation',{name:'Страницы ассортимента'});fireEvent.click(within(pager).getByRole('button',{name:'Далее'}));await screen.findByText('Позиция 20');expect(screen.queryByText('Позиция 0')).toBeNull();
 fireEvent.click(within(pager).getByRole('button',{name:'Далее'}));await screen.findByText('Позиция 40');expect(api).toHaveBeenCalledWith('/v2/autopilot/readiness?offset=20&limit=20');
 fireEvent.click(within(screen.getByRole('navigation',{name:'Страницы ассортимента'})).getByRole('button',{name:'Назад'}));await screen.findByText('Позиция 20');expect(region.querySelectorAll('tbody tr')).toHaveLength(20);
});
