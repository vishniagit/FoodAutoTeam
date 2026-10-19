import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {Expenses,expensePayload} from '../features/finance/Expenses';
import {api} from '../lib/api';
const session=vi.hoisted(()=>({permissions:['finance.read','finance.write']}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../features/finance/FinancialChart',()=>({FinancialChart:()=> <div>График расходов</div>}));
vi.mock('../ui/PeriodPicker',()=>({usePeriod:()=>'',PeriodPicker:()=>null}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const data={since:'2026-01-01',until:'2099-01-01',total:'-45',summary:{debits:'100',credits:'55',net_expense:'45',operations:3,unmatched:0},articles:[{key:'ads',label:'Реклама',amount:'-60'},{key:'compensation',label:'Компенсации',amount:'15'}],unmatched:9,imports:[{id:'r',source:'Счёт логистики',channel:'manual',account:'Общие расходы',rows:1,unmatched:0,revision:1,updated_at:'2026-10-17'}],policies:[]};
function show(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Expenses/></QueryClientProvider>)}
beforeEach(()=>{session.permissions=['finance.read','finance.write'];vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue(data)});
describe('expense workspace',()=>{
 it('opens finance mapping separately without loading or changing legacy rules',async()=>{
  show();await screen.findByText('График расходов');fireEvent.click(screen.getByRole('button',{name:'Правила разнесения'}));
  expect(screen.getByRole('link',{name:'Открыть правила разнесения'}).getAttribute('href')).toBe('/tools/finance-mapping');
  expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
 it('shows a kopeck adjustment without rounding it away',async()=>{
  vi.mocked(api).mockResolvedValue({...data,summary:{...data.summary,debits:'100.01',credits:'100',net_expense:'0.01'}});show();await screen.findByText('График расходов');const values=Array.from(document.querySelectorAll('[data-ui=metric-value]')).map(el=>el.textContent?.replace(/\s/g,''));expect(values[0]).toBe('100,01₽');expect(values[2]).toBe('0,01₽');
 });
 it('keeps money exact and rejects silent rounding, negative and non-finite amounts',()=>{
  expect(expensePayload({day:'2026-10-17',amount:'123456789012,79',article:'other',document:'Счёт 10'},'entry').rows[0].amount).toBe('-123456789012.79');
  for(const amount of ['1.001','-10','Infinity','0','1e9'])expect(()=>expensePayload({day:'2026-10-17',amount,article:'other',document:'Счёт 10'},'entry')).toThrow();
 });
 it('shows gross movements from the server and searches sources without pretending they are period-filtered',async()=>{
  show();await screen.findByText('График расходов');const values=Array.from(document.querySelectorAll('[data-ui=metric-value]')).map(el=>el.textContent?.replace(/\s/g,''));expect(values).toEqual(['100₽','55₽','45₽','0']);
  fireEvent.click(screen.getByRole('button',{name:'Источники'}));await screen.findByText('Счёт логистики');fireEvent.change(screen.getByRole('textbox',{name:'Поиск источника расходов'}),{target:{value:'не существует'}});expect(screen.getByText('Источники не найдены')).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Сбросить поиск'}));expect(screen.getByText('Счёт логистики')).toBeTruthy();
 });
 it('retries the same immutable manual entry after an uncertain response',async()=>{
  let calls=0;vi.mocked(api).mockImplementation(async(_,method)=>{if(method==='POST'){if(++calls===1)throw new Error('Связь прервана');return {id:'saved'}}return data});show();
  fireEvent.click(screen.getByRole('button',{name:'Добавить расход'}));fireEvent.change(screen.getByLabelText('Сумма расхода, ₽'),{target:{value:'123,45'}});fireEvent.change(screen.getByLabelText('Документ или основание'),{target:{value:'Счёт 118'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить расход'}));await screen.findByText('Связь прервана');expect((screen.getByLabelText('Сумма расхода, ₽').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Повторить сохранение'}));await screen.findByText('Расход сохранён.');const writes=vi.mocked(api).mock.calls.filter(c=>c[1]==='POST');expect(writes).toHaveLength(2);expect(writes[1][2]).toEqual(writes[0][2]);expect(writes[0][2]).toMatchObject({control_total:'-123.45',channel:'manual'});
 });
 it('hides write controls for finance.read',async()=>{session.permissions=['finance.read'];show();await screen.findByText('График расходов');expect(screen.queryByRole('button',{name:'Добавить расход'})).toBeNull();await waitFor(()=>expect(api).toHaveBeenCalledTimes(1))});
 it('allows corrected data after a known validation rejection while giving it a fresh identity',async()=>{
  let failed=true;vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='POST'){if(failed)throw Object.assign(new Error('Исправьте основание'),{status:422});return {}}return data});show();fireEvent.click(await screen.findByRole('button',{name:'Добавить расход'}));fireEvent.change(screen.getByLabelText('Сумма расхода, ₽'),{target:{value:'123,45'}});fireEvent.change(screen.getByLabelText('Документ или основание'),{target:{value:'Счёт 118'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить расход'}));await screen.findByText('Исправьте основание');fireEvent.click(screen.getByRole('button',{name:'Исправить данные'}));fireEvent.change(screen.getByLabelText('Сумма расхода, ₽'),{target:{value:'125,50'}});failed=false;fireEvent.click(screen.getByRole('button',{name:'Сохранить расход'}));await screen.findByText('Расход сохранён.');const writes=vi.mocked(api).mock.calls.filter(c=>c[1]==='POST');expect(writes[1][2]).toMatchObject({control_total:'-125.50'});expect(writes[1][2]).not.toEqual(writes[0][2]);
 });
});
