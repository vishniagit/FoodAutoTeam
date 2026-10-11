import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {LotAllocationsWorkspace} from '../components/LotAllocationsWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api),notify=vi.fn();
const member=(write=true):User=>({roles:['finance'],permissions:['finance.read',...(write?['finance.write']:[])],role_names:{},demo:false});
const option=(n:number,version=1)=>({receipt_id:'receipt-'+n,receipt_version:version,order_version:3,lot:'LOT-'+n,sku_code:'SKU-'+n,sku_name:'Synthetic '+n,received:10,defective:1,unit_purchase_cost:'10.00'});
const page=(items:unknown[],next:string|null=null)=>({items,next_cursor:next,has_more:!!next,as_of:'2030-01-01'});
function report(){return {preview_hash:'a'.repeat(64),bases:[option(1),option(2)],charges:[],result:{totals:{purchase_cost:'200.00',additional_cost:'100.01',total_cost:'300.01'},charges:[{charge_id:'charge-1',kind:'freight',method:'quantity',amount:'100.01',source_ref:'Manual freight invoice',conserved:true,shares:[{receipt_id:'receipt-1',amount:'50.01'},{receipt_id:'receipt-2',amount:'50.00'}]}],lots:[1,2].map(n=>({receipt_id:'receipt-'+n,purchase_cost:'100.00',additional_cost:n===1?'50.01':'50.00',total_cost:n===1?'150.01':'150.00',unit_calculation:{unit_cost_rounded:'15.00',rounding_residual:n===1?'0.01':'0.00'}}))},existing_lot_costs:[{id:'cost',receipt_id:'receipt-1',status:'finalized',total_cost:'90.00'}],possible_double_sourcing:true,calculation_version:1,posting_policy:'allocation_evidence_only_no_lot_cost_or_ledger_write'};}
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
function setup(){request.mockImplementation(async(path)=>path.startsWith('/lot-allocations/options')?page([option(1),option(2)]):path==='/lot-allocations/preview'?report():page([]));}
async function select(){await screen.findByLabelText('Выбрать партию LOT-1');fireEvent.click(screen.getByLabelText('Выбрать партию LOT-1'));fireEvent.click(screen.getByLabelText('Выбрать партию LOT-2'));fireEvent.change(screen.getByLabelText('Источник закупочных цен'),{target:{value:'Manual invoice'}});fireEvent.change(screen.getByLabelText('Сумма расхода 1, ₽'),{target:{value:'100.01'}});fireEvent.change(screen.getByLabelText('Источник расхода 1'),{target:{value:'Manual freight invoice'}});}
async function preview(){fireEvent.click(screen.getByRole('button',{name:'Проверить распределение'}));await screen.findByRole('region',{name:'Результат распределения'});}
beforeEach(()=>{request.mockReset();notify.mockReset();setup();});

describe('Распределение расходов партий',()=>{
 it('finance.read может только вручную preview; сохранение скрыто и суммы/копейки берутся с сервера',async()=>{
  render(<LotAllocationsWorkspace user={member(false)} notify={notify}/>);await select();expect(request.mock.calls.every(call=>call[1]===undefined)).toBe(true);await preview();
  expect(screen.getByText(/итог: 300,01 ₽/)).toBeTruthy();expect(screen.getByRole('columnheader',{name:'Разница округления'})).toBeTruthy();expect(screen.getByText('0,01 ₽')).toBeTruthy();expect(screen.getByText('Источник закупочных цен: Manual invoice')).toBeTruthy();expect(screen.getByText('Источник расхода: Manual freight invoice')).toBeTruthy();expect(screen.getByText(/Сумма сохранена точно/)).toBeTruthy();expect(screen.getByText(/Возможен повторный учёт/)).toBeTruthy();expect(screen.queryByRole('button',{name:'Сохранить распределение без проводок'})).toBeNull();
  const payload=request.mock.calls.find(call=>call[0]==='/lot-allocations/preview')?.[2];expect(payload).toMatchObject({receipts:[{receipt_id:'receipt-1',receipt_version:1,order_version:3},{receipt_id:'receipt-2',receipt_version:1,order_version:3}],charges:[{amount:'100.01',source_ref:'Manual freight invoice'}],currency:'RUB'});
 });
 it('сохраняет выбор между cursor страницами и literal search, не загружает весь каталог',async()=>{
  request.mockImplementation(async(path)=>path.startsWith('/lot-allocations/options')?path.includes('cursor=next')||path.includes('q=100')?page([option(2)]):page([option(1)],'next'):path==='/lot-allocations/preview'?report():page([]));
  render(<LotAllocationsWorkspace user={member()} notify={notify}/>);await screen.findByLabelText('Выбрать партию LOT-1');fireEvent.click(screen.getByLabelText('Выбрать партию LOT-1'));fireEvent.click(screen.getByRole('button',{name:'Следующие партии'}));await screen.findByLabelText('Выбрать партию LOT-2');fireEvent.click(screen.getByLabelText('Выбрать партию LOT-2'));expect(screen.getByText(/Выбрано партий: 2/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Поиск партии или товара'),{target:{value:'100%_'}});fireEvent.click(screen.getByRole('button',{name:'Найти партии'}));await waitFor(()=>expect(request.mock.calls.some(call=>call[0]==='/lot-allocations/options?limit=25&q=100%25_')).toBe(true));expect(screen.getAllByText(/Выбранная версия акта 1, заказа 3/)).toHaveLength(2);expect(request.mock.calls.some(call=>call[0]==='/catalog'||call[0]==='/inventory/lots')).toBe(false);
 });
 it('ручная масса обязательна для каждой партии; деньги и масса отправляются строками',async()=>{
  render(<LotAllocationsWorkspace user={member()} notify={notify}/>);await select();fireEvent.change(screen.getByLabelText('База расхода 1'),{target:{value:'manual_weight'}});fireEvent.click(screen.getByRole('button',{name:'Проверить распределение'}));await screen.findByText('Укажите положительную объявленную массу и источник для каждой партии.');expect(request.mock.calls.some(call=>call[0].endsWith('/preview'))).toBe(false);
  for(const n of [1,2]){fireEvent.change(screen.getByLabelText('Масса партии LOT-'+n+', кг'),{target:{value:n===1?'0.000001':'123456.123456'}});fireEvent.change(screen.getByLabelText('Источник массы LOT-'+n),{target:{value:'Manual scale document '+n}});}
  fireEvent.change(screen.getByLabelText('Сумма расхода 1, ₽'),{target:{value:'1234567890123456.79'}});await preview();const body=request.mock.calls.find(call=>call[0].endsWith('/preview'))?.[2];expect(body).toMatchObject({receipts:[{weight_kg:'0.000001',weight_source_ref:'Manual scale document 1'},{weight_kg:'123456.123456',weight_source_ref:'Manual scale document 2'}],charges:[{method:'manual_weight',amount:'1234567890123456.79'}]});
 });
 it('CAS/network ошибка сохраняет hash, исходные версии и тот же idempotency payload для повтора',async()=>{
  let saves=0;request.mockImplementation(async(path,method)=>path.startsWith('/lot-allocations/options')?page([option(1),option(2)]):path==='/lot-allocations/preview'?report():path==='/lot-allocations'&&method==='POST'?++saves===1?Promise.reject(new Error('База изменилась')):{...report(),id:'saved',unchanged:true,basis_current:{all_current:false}}:page([]));
  render(<LotAllocationsWorkspace user={member()} notify={notify}/>);await select();await preview();fireEvent.click(screen.getByRole('button',{name:'Сохранить распределение без проводок'}));await screen.findByText('База изменилась');expect((screen.getByLabelText('Источник закупочных цен').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Повторить сохранение с тем же ключом'}));await screen.findByText(/Сохранено распределение saved/);const calls=request.mock.calls.filter(call=>call[0]==='/lot-allocations'&&call[1]==='POST');expect(calls).toHaveLength(2);expect(calls[1][2]).toEqual(calls[0][2]);expect(calls[0][2]).toMatchObject({preview_hash:'a'.repeat(64),receipts:[{receipt_version:1,order_version:3},{receipt_version:1,order_version:3}]});expect(notify).toHaveBeenCalledWith('Исходное распределение подтверждено');
 });
 it('редактирование источника аннулирует старый preview и возможность записи',async()=>{
  render(<LotAllocationsWorkspace user={member()} notify={notify}/>);await select();await preview();fireEvent.change(screen.getByLabelText('Источник закупочных цен'),{target:{value:'Changed source'}});expect(screen.queryByRole('region',{name:'Результат распределения'})).toBeNull();expect(screen.queryByRole('button',{name:'Сохранить распределение без проводок'})).toBeNull();
 });
 it('поздний финансовый preview предыдущей равной User сессии не раскрывает суммы',async()=>{
  const old=deferred<unknown>(),user=member();request.mockImplementation(path=>path==='/lot-allocations/preview'?old.promise:Promise.resolve(path.startsWith('/lot-allocations/options')?page([option(1),option(2)]):page([])));
  const view=render(<LotAllocationsWorkspace user={user} notify={notify}/>);await select();fireEvent.click(screen.getByRole('button',{name:'Проверить распределение'}));view.rerender(<LotAllocationsWorkspace user={{...user}} notify={notify}/>);await screen.findByText(/Выбрано партий: 0/);await act(async()=>old.resolve(report()));expect(screen.queryByRole('region',{name:'Результат распределения'})).toBeNull();expect(screen.queryByText(/300,01/)).toBeNull();
 });
 it('revoked finance.read немедленно скрывает данные, поздний save не вызывает notify',async()=>{
  const old=deferred<unknown>();request.mockImplementation(path=>path==='/lot-allocations'?old.promise:Promise.resolve(path.startsWith('/lot-allocations/options')?page([option(1),option(2)]):path.endsWith('/preview')?report():page([])));
  const view=render(<LotAllocationsWorkspace user={member()} notify={notify}/>);await select();await preview();fireEvent.click(screen.getByRole('button',{name:'Сохранить распределение без проводок'}));view.rerender(<LotAllocationsWorkspace user={{...member(),permissions:[]}} notify={notify}/>);await act(async()=>old.resolve({...report(),id:'saved',unchanged:false}));expect(screen.getByText('Нет доступа к распределению расходов.')).toBeTruthy();expect(screen.queryByText(/300,01/)).toBeNull();expect(notify).not.toHaveBeenCalled();
 });
 it('обновлённые options явно отмечают устаревший выбор; источник заменяется только ручным перевыбором',async()=>{
  let current=1;request.mockImplementation(async(path)=>path.startsWith('/lot-allocations/options')?page([option(1,current),option(2,current)]):path.endsWith('/preview')?report():page([]));
  render(<LotAllocationsWorkspace user={member()} notify={notify}/>);await select();current=4;fireEvent.click(screen.getByRole('button',{name:'Обновить список партий'}));await screen.findAllByText('Выбранная версия устарела; уберите и выберите партию заново.');
  for(const n of [1,2]){fireEvent.click(screen.getByLabelText('Выбрать партию LOT-'+n));fireEvent.click(screen.getByLabelText('Выбрать партию LOT-'+n));}
  await preview();const body=request.mock.calls.find(call=>call[0].endsWith('/preview'))?.[2];expect(body).toMatchObject({receipts:[{receipt_version:4},{receipt_version:4}]});
 });
 it('устаревшие версии на preview не сохраняются и требуют обновления выбора',async()=>{
  request.mockImplementation(async(path)=>path.startsWith('/lot-allocations/options')?page([option(1),option(2)]):path.endsWith('/preview')?Promise.reject(new Error('Партия или заказ изменились; повторите предпросмотр')):page([]));
  render(<LotAllocationsWorkspace user={member()} notify={notify}/>);await select();fireEvent.click(screen.getByRole('button',{name:'Проверить распределение'}));await screen.findByText('Партия или заказ изменились; повторите предпросмотр');expect(screen.queryByRole('button',{name:'Сохранить распределение без проводок'})).toBeNull();expect(request.mock.calls.some(call=>call[0]==='/lot-allocations'&&call[1]==='POST')).toBe(false);
 });
});
