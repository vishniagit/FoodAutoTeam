import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {CashSplitForm} from '../features/finance/CashSplitForm';
import {PnlSalesBudgetImport} from '../features/finance/PnlSalesBudgetImport';
import {api} from '../lib/api';
import type {CashOperation} from '../features/finance/cash';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const operation:CashOperation={id:'split-bank',version:1,paid_on:'2026-10-10',period:'2026-10-01',amount:'1000000.00',account:'manual',direction:'in',kind:'financing',category_code:'financing',category:'Кредиты',counterparty:'Тест',note:'',vat:null,planned:false,review:false,source:{},links:{}};
const dictionary={accounts:[{code:'manual',name:'Счёт',version:1}],categories:[{code:'financing',name:'Кредиты',kind:'financing'},{code:'interest',name:'Проценты',kind:'financial_expense'}],payroll_access:false};
function mount(node:React.ReactNode){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}>{node}</QueryClientProvider>)}
function fields(){fireEvent.change(screen.getByLabelText('Сумма части 1, ₽'),{target:{value:'984000'}});fireEvent.change(screen.getByLabelText('Сумма части 2, ₽'),{target:{value:'16000'}});fireEvent.change(screen.getByLabelText('Статья части 2'),{target:{value:'interest'}});fireEvent.change(screen.getByLabelText('Основание разделения'),{target:{value:'Условия финансирования по документу'}})}
beforeEach(()=>{vi.mocked(api).mockReset()});afterEach(cleanup);

it('requires an exact preview before saving and preserves the original bank operation',async()=>{
 const done=vi.fn();vi.mocked(api).mockImplementation(async path=>path.endsWith('/preview')?{valid:true,total:'1000000.00',difference:'0.00'}:operation);
 mount(<CashSplitForm operation={operation} dictionary={dictionary} onDone={done}/>);fields();
 expect((screen.getByRole('button',{name:'Сохранить разделение'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Проверить разделение'}));await screen.findByText(/Осталось распределить/);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить разделение'}));await waitFor(()=>expect(done).toHaveBeenCalled());
 const write=vi.mocked(api).mock.calls.find(c=>c[0].endsWith('/split'));expect(write?.[2]).toMatchObject({version:1,request_key:expect.any(String),parts:[expect.objectContaining({amount:'984000.00',kind:'financing'}),expect.objectContaining({amount:'16000.00',kind:'financial_expense'})]});
 expect(vi.mocked(api).mock.calls.some(c=>c[1]==='PATCH'||c[1]==='DELETE')).toBe(false);
});

it('keeps entered amounts on a conflict and uses the same request when a response is lost',async()=>{
 let lost=true;vi.mocked(api).mockImplementation(async path=>{if(path.endsWith('/preview'))return {valid:true,total:'1000000.00',difference:'0.00'};if(lost){lost=false;throw Error('Соединение прервано')}return operation});
 mount(<CashSplitForm operation={operation} dictionary={dictionary} onDone={vi.fn()}/>);fields();fireEvent.click(screen.getByRole('button',{name:'Проверить разделение'}));await screen.findByText(/Осталось распределить/);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить разделение'}));await screen.findByText(/Результат сохранения неизвестен/);fireEvent.click(screen.getByRole('button',{name:'Повторить сохранение'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.filter(c=>c[0].endsWith('/split'))).toHaveLength(2));
 const calls=vi.mocked(api).mock.calls.filter(c=>c[0].endsWith('/split'));expect(calls[0][2]).toEqual(calls[1][2]);
});

it('previews saved sales for the chosen month and fills only the budget draft',async()=>{
 const use=vi.fn();vi.mocked(api).mockImplementation(async path=>path.endsWith('budget-import-sources')?{items:[{id:'saved',name:'План затрат'}]}:{rows:[{month:'2026-08',code:'sales',amount:'14925233.00',source_note:'план затрат!T64',error:null,column:'T',cached_formula:true}],months:[{month:'2026-08',code:'sales',amount:'14925233.00',source_note:'',error:null,column:'T'}],errors:[],skipped_columns:[{column:'U',code:'duplicate_period'}]});
 mount(<PnlSalesBudgetImport month="2026-08" currentValue="15000000.00" disabled={false} onUse={use}/>);fireEvent.click(screen.getByRole('button',{name:'Бюджет продаж из таблицы'}));await screen.findByRole('option',{name:'План затрат'});
 fireEvent.change(screen.getByLabelText('Сохранённый план затрат'),{target:{value:'saved'}});fireEvent.click(screen.getByRole('button',{name:'Предпросмотр сохранённого плана'}));await screen.findByText(/Пропущены колонки/);
 const transfer=screen.getByRole('button',{name:'Перенести выручку в план 2026-08'});expect((transfer as HTMLButtonElement).disabled).toBe(true);fireEvent.click(screen.getByRole('checkbox'));fireEvent.click(transfer);expect(use).toHaveBeenCalledWith('14925233.00');
 expect(vi.mocked(api).mock.calls.filter(c=>c[1]&&c[1]!=='GET').map(c=>c[0])).toEqual(['/pnl/2026-08/import-preview']);
});
