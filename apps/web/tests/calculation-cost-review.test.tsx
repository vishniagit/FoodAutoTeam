import {fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {CalculationBulkCosts} from '../features/finance/CalculationBulkCosts';
import {CalculationCenter} from '../features/finance/CalculationCenter';
import {CalculationSources} from '../features/finance/CalculationSources';
import {api} from '../lib/api';
import type {CalculationProduct,CostCandidate} from '../features/finance/calculations';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('as_of=2026-10-21'),useRouter:()=>({replace:vi.fn()})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['finance.read','finance.write']})}));
const product:CalculationProduct={id:'one',code:'COST-1',name:'Апельсин набор 6 шт.',category:'Батончики',status:'active',cost_version:4,cost:null,planned_cost:null,unit:null,source_ref:null,legacy_cost:null,channels:[]};
const candidates:CostCandidate[]=[{id:'source-main',version:3,status:'review',sheet:'Юнит',source_line:7,cost:'281',unit:null,name:product.name,code:product.code,issues:[],source_ref:'Документ юнит',document:'Юнит-экономика',source_group:'main'}, {id:'source-old',version:2,status:'review',sheet:'Себес',source_line:5,cost:'280.091437858',unit:null,name:product.name,code:product.code,issues:[],source_ref:'Документ себес',document:'История',source_group:'old'}];
function show(child:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});render(<QueryClientProvider client={client}>{child}</QueryClientProvider>)}
beforeEach(()=>{vi.mocked(api).mockReset()});

describe('cost review decisions',()=>{
 it('keeps source explanations open once and preserves the chosen unit and common parameters through filtering',async()=>{
  vi.mocked(api).mockResolvedValue({items:[{...product,candidates}],unmatched:[]});
  show(<CalculationBulkCosts asOf="2026-10-21" write/>);
  const directory=within(await screen.findByRole('region',{name:'Источники стоимости'}));
  expect(directory.getAllByText('Юнит-экономика · Юнит')).toHaveLength(1);
  expect(directory.getByText('История · Себес')).toBeTruthy();
  fireEvent.click(screen.getByRole('radio',{name:'Выбрать Юнит, строка 7 для COST-1'}));
  fireEvent.change(screen.getByLabelText('Единица продажи для COST-1'),{target:{value:'набор 6 шт.'}});
  fireEvent.change(screen.getByLabelText('Дата действия группы'),{target:{value:'2026-10-01'}});
  fireEvent.change(screen.getByLabelText('Основание подтверждения группы'),{target:{value:'Счёт производителя'}});
  fireEvent.change(screen.getByLabelText('Поиск в группе'),{target:{value:'Не существует'}});
  expect(screen.queryByRole('radio')).toBeNull();
  expect(screen.getByText('Выбрано товаров: 1')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Поиск в группе'),{target:{value:''}});
  expect((screen.getByRole('radio',{name:'Выбрать Юнит, строка 7 для COST-1'}) as HTMLInputElement).checked).toBe(true);
  expect((screen.getByLabelText('Единица продажи для COST-1') as HTMLInputElement).value).toBe('набор 6 шт.');
  expect((screen.getByLabelText('Дата действия группы') as HTMLInputElement).value).toBe('2026-10-01');
  expect((screen.getByLabelText('Основание подтверждения группы') as HTMLInputElement).value).toBe('Счёт производителя');
  expect(vi.mocked(api).mock.calls.every(([,method])=>method!=='POST')).toBe(true);
 });

 it('requires a source, unit, date and acknowledgement before a single group request',async()=>{
  vi.mocked(api).mockImplementation(async(path,method)=>method==='POST'?{total:1,unchanged:false}:{items:[{...product,candidates}],unmatched:[]});
  show(<CalculationBulkCosts asOf="2026-10-21" write/>);
  const confirm=await screen.findByRole('button',{name:'Подтвердить выбранные'});
  expect((confirm as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByLabelText('Дата действия группы') as HTMLInputElement).value).toBe('');
  expect(screen.getByText('В источнике: 280.091437858 ₽ · сохраняется 280.091438 ₽')).toBeTruthy();
  fireEvent.click(screen.getByRole('radio',{name:'Выбрать Юнит, строка 7 для COST-1'}));
  fireEvent.change(screen.getByLabelText('Единица продажи для COST-1'),{target:{value:'набор 6 шт.'}});
  fireEvent.change(screen.getByLabelText('Дата действия группы'),{target:{value:'2026-10-01'}});
  fireEvent.change(screen.getByLabelText('Основание подтверждения группы'),{target:{value:'Проверен документ производителя'}});
  expect((confirm as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('checkbox',{name:'Источники, комплектация и дата выбранных товаров проверены'}));
  fireEvent.click(confirm);
  await screen.findByText('Подтверждено товаров: 1. Стоимость сохранена с источниками и датой.');
  const calls=vi.mocked(api).mock.calls.filter(call=>call[1]==='POST');
  expect(calls).toHaveLength(1);
  expect(calls[0][2]).toMatchObject({effective_on:'2026-10-01',items:[{sku_id:'one',source_row_id:'source-main',source_version:3,expected_version:4,unit:'набор 6 шт.'}]});
 });

 it('limits the initial overview and searches beyond its first 15 items',async()=>{
  const products=Array.from({length:21},(_,index)=>({...product,id:'sku-'+index,code:'CODE-'+index,name:'Товар '+index}));
  vi.mocked(api).mockImplementation(async()=>({items:products,total:21,missing:21}));
  show(<CalculationCenter/>);
  const table=await screen.findByRole('table');
  expect(within(table).getAllByRole('row')).toHaveLength(16);
  expect(screen.queryByText('Товар 20')).toBeNull();
  fireEvent.change(screen.getByLabelText('Поиск по ассортименту'),{target:{value:'Товар 20'}});
  expect(within(table).getByText('Товар 20')).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Поиск по ассортименту'),{target:{value:''}});
  fireEvent.click(screen.getByRole('button',{name:'Показать ещё 15'}));
  expect(within(table).getAllByRole('row')).toHaveLength(22);
 });

 it('counts repeated source issues once and loads the next 15 without losing filters',async()=>{
  const issue='Нужно подтвердить дату действия стоимости';
  vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/imports')?{items:[]}:path.includes('/rows?')?{total:16,offset:path.includes('offset=15')?15:0,limit:15,issues_summary:[{issue,count:16}],items:Array.from({length:path.includes('offset=15')?1:15},(_,index)=>({id:path.includes('offset=15')?'last':'row-'+index,import_id:'batch',kind:'cost',sheet:'Юнит',source_line:index+7,payload:{name:path.includes('offset=15')?'Последняя строка':'Товар '+index,code:'CODE-'+index,cost:'281',raw:{}},issues:[issue],sku_id:null,status:'review',version:1,resolution:{}}))}:{items:[]});
  show(<CalculationSources products={[product]} write/>);
  await screen.findByText('Показано 15 из 16 строк');
  expect(screen.getAllByText(/Нужно подтвердить дату действия стоимости/)).toHaveLength(1);
  fireEvent.click(screen.getByRole('button',{name:'Показать ещё 15'}));
  await screen.findByText('Последняя строка');
  expect(screen.getByText('Показано 16 из 16 строк')).toBeTruthy();
  expect(vi.mocked(api).mock.calls.some(call=>call[0].includes('kind=cost')&&call[0].includes('offset=15'))).toBe(true);
 });

 it('shows a proposed code beside source and catalog facts before explicit approval',async()=>{
  const wine={...product,id:'wine',code:'1201008141',name:'Батончики Вино 6 штук'};
  const source={id:'unmatched',import_id:'batch',kind:'cost',sheet:'Юнит',source_line:12,payload:{name:'Вино 6 штук',code:'201008141',cost:'300',raw:{}},issues:['Нет точного совпадения с SKU'],sku_id:null,status:'review',version:7,resolution:{}};
  vi.mocked(api).mockImplementation(async(path,method)=>method==='POST'?{id:'unmatched',version:8,status:'linked'}:path.endsWith('/imports')?{items:[]}:path.includes('/comparison?')?{source:{name:source.payload.name,code:source.payload.code,ingredients:null,weight:null,barcodes:[]},catalog:{name:wine.name,code:wine.code,ingredients:'Орех, какао',weight:'180',barcodes:['460000000001']}}:{total:1,offset:0,limit:15,issues_summary:[],items:[source]});
  show(<CalculationSources products={[wine]} write/>);
  fireEvent.click(await screen.findByRole('button',{name:'Сверить строку'}));
  expect(screen.getByText(/Предложенная связь: 201008141 → 1201008141/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Проверить предложенный товар'}));
  await screen.findByText('Состав: Орех, какао');
  expect(screen.getByText('Штрихкод: 460000000001')).toBeTruthy();
  expect(screen.getByText('Вес, г: Нет в источнике')).toBeTruthy();
  expect(vi.mocked(api).mock.calls.filter(call=>call[1]==='POST')).toHaveLength(0);
  fireEvent.change(screen.getByLabelText('Основание решения'),{target:{value:'Сверены вес и комплектация по документу'}});
  fireEvent.click(screen.getByRole('button',{name:'Подтвердить связь'}));
  await screen.findByText('Решение по строке сохранено.');
  expect(vi.mocked(api).mock.calls.find(call=>call[1]==='POST')?.[2]).toMatchObject({version:7,sku_id:'wine',action:'link'});
 });
});
