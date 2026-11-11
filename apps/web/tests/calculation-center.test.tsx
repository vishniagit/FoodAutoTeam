import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {CalculationCenter} from '../features/finance/CalculationCenter';
import {CalculationCosts} from '../features/finance/CalculationCosts';
import {CalculationScenario,ScenarioResult} from '../features/finance/CalculationScenario';
import {CalculationBudget} from '../features/finance/CalculationBudget';
import {CalculationForecast} from '../features/finance/CalculationForecast';
import {api} from '../lib/api';
import type {CalculationPreview,CalculationProduct} from '../features/finance/calculations';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const nav=vi.hoisted(()=>({query:'sku=sku&as_of=2026-10-21',replace:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(nav.query),useRouter:()=>({replace:nav.replace})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['finance.read','finance.write','ideas.write']})}));
const product:CalculationProduct={id:'sku',code:'1201008119',name:'Апельсин 6 шт.',category:'Батончики',status:'active',cost_version:0,cost:null,planned_cost:null,unit:null,source_ref:null,legacy_cost:null,channels:['WB','Ozon']};
const preview:CalculationPreview={kind:'economics',inputs:{source_ref:'Документ ставок'},preview_hash:'a'.repeat(64),cost_is_plan:true,cost:null,result:{state:'ready',profit:'249.91',margin_pct:'24.99',minimum_price:'777.99',break_even_price:'583.49',period_after_overhead:'23990.86',breakdown:[{label:'Цена продавца',amount:'1000'},{label:'Реклама',amount:'100'}]}};
function show(child:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});return {client,...render(<QueryClientProvider client={client}>{child}</QueryClientProvider>)}}
beforeEach(()=>{vi.mocked(api).mockReset();nav.replace.mockReset();nav.query='sku=sku&as_of=2026-10-21';vi.mocked(api).mockImplementation(async(path)=>path===('/calculation-center?as_of=2026-10-21')?{as_of:'2026-10-21',items:[product],total:1,missing:1,can_write:true}:{items:[]})});

describe('calculation workspace',()=>{
 it('shows unknown actual units and the pack action without zero-filled observations',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path.includes('/facts?')?{complete:false,unit_factor_confirmed:false,units:null,calendar_daily_average:null,registered_global_stock:10,reason:'Нужна история наличия',next_action:{label:'Проверить комплектацию',href:'/products/sku/channels'},observations:[{day:'2026-10-20',units:null,stock:null}]}:{items:[]});
  show(<CalculationScenario kind="procurement" product={product} asOf="2026-10-21" write/>);
  fireEvent.change(screen.getByLabelText('Площадка'),{target:{value:'wb'}});
  await screen.findByText(/Комплектация не подтверждена/);
  expect(screen.getByText(/продано — ед/)).toBeTruthy();
  expect(screen.getByRole('link',{name:'Проверить комплектацию'}).getAttribute('href')).toBe('/products/sku/channels');
 });
 it('shows unknown cost and keeps product/date when navigating between blocks',async()=>{
  show(<CalculationCenter/>);await screen.findByRole('heading',{name:'Готовность расчётов'});
  expect(screen.getByRole('link',{name:'Экономика товара'}).getAttribute('href')).toContain('sku=sku&as_of=2026-10-21');
  expect(screen.getByRole('link',{name:'Рассчитать'}).getAttribute('href')).toContain('sku=sku');
  expect(screen.getByText('Нужен источник')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Дата расчёта'),{target:{value:'2026-09-01'}});expect(nav.replace).toHaveBeenCalledWith(expect.stringContaining('as_of=2026-09-01'));
 });
 it('does not silently replace a cost draft after a concurrent version appears',async()=>{
  const {client}=show(<CalculationCosts product={product} asOf="2026-10-21" write/>);
  fireEvent.change(await screen.findByLabelText('Единица продажи'),{target:{value:'набор 6 шт.'}});
  vi.mocked(api).mockImplementation(async()=>({items:[{id:'new',version:2,effective_on:'2026-10-21',state:'planned',unit:'набор',unit_cost:'300',source_ref:'Другой счёт',lines:[],snapshot:{dependencies:[]}}]}));
  await client.invalidateQueries({queryKey:['calculation-costs','sku']});
  expect((screen.getByLabelText('Единица продажи') as HTMLInputElement).value).toBe('набор 6 шт.');
 });
 it('reuses a saved composition as an editable new version and keeps its fractional quantities',async()=>{
  const version={id:'cost-v4',version:4,effective_on:'2026-10-01',state:'confirmed',unit:'набор',unit_cost:'285.92',source_ref:'Расчёт упаковки',source_row_id:null,snapshot:{dependencies:[]},created_at:'2026-10-01',lines:[{label:'Товар',kind:'product',quantity:'1',unit_price:'246',unit:'набор',source_ref:'Счёт',amount:'246'},{label:'Этикетка',kind:'packaging',quantity:'0.008',unit_price:'4990',unit:'рулон',source_ref:'Норма этикетки',amount:'39.92'}]};
  vi.mocked(api).mockImplementation(async(path,method)=>path.endsWith('/costs')?method==='POST'?{...version,id:'cost-v5',version:5}:{items:[version]}:{items:[product]});
  show(<CalculationCosts product={product} asOf="2026-10-21" write/>);
  fireEvent.click(await screen.findByText('Использовать сохранённый состав'));
  fireEvent.click(screen.getByRole('button',{name:'Подставить состав для правки'}));
  expect((screen.getAllByLabelText('Норма расхода')[1] as HTMLInputElement).value).toBe('0.008');
  expect((screen.getByLabelText('Единица продажи') as HTMLInputElement).value).toBe('набор');
  fireEvent.change(screen.getAllByLabelText('Цена за единицу, ₽')[1],{target:{value:'5100'}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить версию стоимости'}));
  await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path,method])=>path.endsWith('/costs')&&method==='POST')).toBe(true));
  const body=vi.mocked(api).mock.calls.find(([path,method])=>path.endsWith('/costs')&&method==='POST')?.[2];
  expect(body).toMatchObject({expected_version:4,state:'planned',effective_on:'2026-10-21',source_row_id:null,lines:[{label:'Товар',quantity:'1',unit_price:'246'},{label:'Этикетка',quantity:'0.008',unit_price:'5100'}]});
  expect(version.lines[1].unit_price).toBe('4990');
 });
 it('clears stale economics after an input changes and saves the calculated snapshot',async()=>{
  vi.mocked(api).mockImplementation(async(path,method)=>path.endsWith('/preview')?preview:path.endsWith('/records')&&method==='POST'?{id:'saved'}:{items:[]});
  show(<CalculationScenario kind="economics" product={product} asOf="2026-10-21" write/>);
  for(const [label,value] of [['Цена продавца, ₽','1000'],['Удержания, %','30'],['Реклама, %','10'],['Целевая маржа, %','15'],['Логистика площадки / ед., ₽','50'],['Фулфилмент / ед., ₽','20'],['Другие прямые / ед., ₽','0'],['Продажи за период, ед.','100'],['Общие расходы периода, ₽','1000'],['Источник параметров','Документ ставок']])fireEvent.change(screen.getByLabelText(label),{target:{value}});
  fireEvent.click(screen.getByRole('button',{name:'Рассчитать'}));await screen.findByText(/Использована плановая стоимость/);
  fireEvent.change(screen.getByLabelText('Цена продавца, ₽'),{target:{value:'1100'}});
  expect(screen.queryByRole('button',{name:'Сохранить расчёт'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Рассчитать'}));fireEvent.click(await screen.findByRole('button',{name:'Сохранить расчёт'}));
  await screen.findByText('Расчёт сохранён с источниками и версией стоимости.');
  const saved=vi.mocked(api).mock.calls.find(call=>call[0].endsWith('/records')&&call[1]==='POST');
  expect(saved?.[2]).toMatchObject({preview_hash:'a'.repeat(64),inputs:preview.inputs});
 });
 it('keeps missing costs and stockout gaps visible instead of fabricating profit',()=>{
  show(<ScenarioResult preview={{...preview,result:{state:'blocked',profit:null,reasons:['Нет стоимости на выбранную дату']}}}/>);
  expect(screen.getByText('Нет стоимости на выбранную дату')).toBeTruthy();expect(screen.getAllByText('Нет данных').length).toBeGreaterThan(0);
 });
 it('shows a cash gap and keeps actual expenses separate from planned cashflow',async()=>{
  const line={day:'2026-10-22',direction:'out',category:'procurement',amount:'300',external_ref:'pay-1',source_ref:'Счёт поставщика',balance:'-200'};
  vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/preview')?{preview_hash:'b'.repeat(64),inputs:{},actual_opex:{count:2,total:'50'},result:{opening_cash:'100',inflow:'0',outflow:'300',closing_cash:'-200',funding_gap:'200',minimum_cash:'-200',daily:[line]}}:{items:[]});
  show(<CalculationBudget asOf="2026-10-21" write/>);
  for(const [label,value] of [['Конец периода','2026-10-31'],['Деньги на начало, ₽','100'],['Основание бюджета','Бюджет октября'],['Сумма, ₽','300'],['Номер платежа или этапа','pay-1'],['Документ','Счёт поставщика']])fireEvent.change(screen.getByLabelText(label),{target:{value}});
  fireEvent.click(screen.getByRole('button',{name:'Рассчитать движение денег'}));await screen.findByText(/План содержит кассовый разрыв/);
  expect(screen.getByText(/не добавляются в сценарий повторно/)).toBeTruthy();
 });
 it('applies an explicit reliable demand forecast to procurement',async()=>{
  const apply=vi.fn();vi.mocked(api).mockImplementation(async()=>({preview_hash:'c'.repeat(64),inputs:{},result:{state:'ready',reliable:true,daily:'5.000000',forecast_30d:'150',observed_days:30,recorded_oos_days:2,xyz:'X',variation:'0',algorithm:'weighted56-v1',backtest:{samples:14,mae:'0'},daily_forecast:[]}}));
  show(<CalculationForecast sku="sku" asOf="2026-10-21" write onApplyForecast={apply}/>);
  fireEvent.change(screen.getByLabelText('История спроса'),{target:{value:'2026-10-01;5;100'}});fireEvent.change(screen.getByLabelText('Источник истории'),{target:{value:'Проверенная история'}});
  fireEvent.click(screen.getByRole('button',{name:'Рассчитать прогноз'}));fireEvent.click(await screen.findByRole('button',{name:'Подставить средний прогноз в закупку'}));
  expect(apply).toHaveBeenCalledWith('5.000000',expect.stringContaining('Проверенная история'));
 });
});
