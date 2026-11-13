import {fireEvent,render,screen,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {PnlSheet} from '../features/finance/PnlSheet';
import {PnlSheetHistory} from '../features/finance/PnlSheetHistory';
import type {PnlReport} from '../features/finance/pnl';
import type {PnlSheetBatch} from '../features/finance/pnlSheetModel';
import {api} from '../lib/api';
import {pnlFixture} from './pnl-fixtures';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(),usePathname:()=>'/finance/pnl',useRouter:()=>({push:vi.fn()})}));
function reports():PnlReport[]{return ['2026-08','2026-09','2026-10'].map(month=>({...pnlFixture(),month,status:month==='2026-08'?'closed':'draft',layout:[{kind:'row',code:'sales'},{kind:'row',code:'cogs'},{kind:'total',code:'gross_profit'},{kind:'row',code:'taxes'},{kind:'total',code:'net_profit'}]}))}
function mount(component=<PnlSheet month="2026-10"/>){render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}>{component}</QueryClientProvider>)}
function receipt(body:PnlSheetBatch,months:PnlReport[]){return {request_key:body.request_key,mode:body.mode,months,changed_cells:body.months.length,actor:'Руководитель',created_at:'2026-11-13T10:00:00Z'}}
beforeEach(()=>{vi.mocked(api).mockReset();vi.spyOn(window,'confirm').mockReturnValue(true)});
describe('interactive multi-month P&L workspace',()=>{
 it('keeps editable inputs mounted, protects closed months and posts one atomic draft with a reason',async()=>{
  let data=reports();vi.mocked(api).mockImplementation(async(url,method,body)=>{if(method==='POST'){data=data.map(month=>({...month,version:month.version+1}));return receipt(body as PnlSheetBatch,data)}if(url.startsWith('/pnl-sheet?'))return {since:'2026-08',until:'2026-10',months:data};throw new Error('Unexpected request '+url)});
  mount();const field=await screen.findByLabelText('Себестоимость — октябрь 2026');field.focus();fireEvent.change(field,{target:{value:'220,75'}});expect(screen.getByLabelText('Себестоимость — октябрь 2026')).toBe(field);expect(document.activeElement).toBe(field);
  expect(screen.queryByLabelText('Себестоимость — август 2026')).toBeNull();fireEvent.change(screen.getByLabelText('Налоги — сентябрь 2026'),{target:{value:'0'}});fireEvent.change(screen.getByLabelText('Причина изменений'),{target:{value:'Акт руководителя'}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить изменения'}));await screen.findByText('Сохранено: 2 ячеек. Версии месяцев обновлены.');
  const calls=vi.mocked(api).mock.calls.filter(call=>call[1]==='POST');expect(calls).toHaveLength(1);const batch=calls[0][2] as PnlSheetBatch;expect(batch.request_key).toMatch(/^[a-f0-9-]{36}$/);expect(batch.months.map(month=>month.month)).toEqual(['2026-09','2026-10']);expect(batch.reason).toBe('Акт руководителя');
  expect(batch.months[1].lines).toEqual(expect.arrayContaining([expect.objectContaining({code:'cogs',amount:'220.75',mode:'replace',verified:false,source_note:'Акт руководителя'})]));
 });
 it('preserves a conflict draft and requires explicit version review before another save',async()=>{
  const data=reports();vi.mocked(api).mockImplementation(async(url,method)=>{if(method==='POST')throw Object.assign(new Error('Версия изменилась'),{status:409});if(url.startsWith('/pnl-sheet?'))return {since:'2026-08',until:'2026-10',months:data};throw new Error(url)});
  mount();fireEvent.change(await screen.findByLabelText('Себестоимость — октябрь 2026'),{target:{value:'234,56'}});fireEvent.change(screen.getByLabelText('Причина изменений'),{target:{value:'Уточнение акта'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить изменения'}));await screen.findByText('Версия изменилась');
  expect((screen.getByLabelText('Себестоимость — октябрь 2026') as HTMLInputElement).value).toBe('234,56');expect((screen.getByRole('button',{name:'Сохранить изменения'}) as HTMLButtonElement).disabled).toBe(true);expect(screen.getByRole('button',{name:'Сверить версии месяцев'})).toBeTruthy();
 });
 it('retries the identical idempotent batch after a lost response and honors a newly closed month',async()=>{
  let data=reports(),calls=0;vi.mocked(api).mockImplementation(async(url,method,body)=>{if(method==='POST'){calls++;if(calls===1)throw Object.assign(new Error('Ответ потерян'),{status:503});data=data.map(month=>month.month==='2026-10'?{...month,status:'closed',version:9}:month);return {...receipt(body as PnlSheetBatch,data),replayed:true}}if(url.startsWith('/pnl-sheet?'))return {since:'2026-08',until:'2026-10',months:data};throw new Error(url)});
  mount();fireEvent.change(await screen.findByLabelText('Себестоимость — октябрь 2026'),{target:{value:'245,01'}});fireEvent.change(screen.getByLabelText('Причина изменений'),{target:{value:'Акт поставщика'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить изменения'}));const retry=await screen.findByRole('button',{name:'Проверить результат сохранения'});
  expect(screen.queryByLabelText('Себестоимость — октябрь 2026')).toBeNull();expect(document.getElementById('pnl-sheet-2026-10-cogs')?.textContent).toContain('245,01');fireEvent.click(retry);await screen.findByText('Сохранено: 1 ячеек. Версии месяцев обновлены.');
  const posts=vi.mocked(api).mock.calls.filter(call=>call[1]==='POST');expect(posts).toHaveLength(2);expect(posts[1][2]).toEqual(posts[0][2]);expect(screen.queryByLabelText('Себестоимость — октябрь 2026')).toBeNull();
 });
 it('uses a paste preview, skips totals and makes the entire range one undoable action',async()=>{
  const data=reports();vi.mocked(api).mockResolvedValue({since:'2026-08',until:'2026-10',months:data});mount();const cell=await screen.findByLabelText('Себестоимость — сентябрь 2026');fireEvent.paste(cell,{clipboardData:{getData:()=> '210,25\t220,75\n0\t10.01'}});
  const dialog=await screen.findByRole('dialog',{name:'Вставка диапазона P&L'});expect((cell as HTMLInputElement).value).toBe('200.01');expect(within(dialog).getByText('Доступно ячеек: 4. Пропущено: 0.')).toBeTruthy();fireEvent.click(within(dialog).getByRole('button',{name:'Перенести в черновик'}));expect((cell as HTMLInputElement).value).toBe('210,25');expect((screen.getByLabelText('Налоги — октябрь 2026') as HTMLInputElement).value).toBe('10.01');
  fireEvent.click(screen.getByRole('button',{name:'Отменить действие'}));expect((cell as HTMLInputElement).value).toBe('200.01');expect((screen.getByLabelText('Налоги — октябрь 2026') as HTMLInputElement).value).toBe('');fireEvent.click(screen.getByRole('button',{name:'Повторить действие'}));expect((cell as HTMLInputElement).value).toBe('210,25');
 });
 it('rejects a source drilldown from a newer month version while retaining the draft',async()=>{
  const data=reports();vi.mocked(api).mockImplementation(async url=>url.startsWith('/pnl-sheet?')?{since:'2026-08',until:'2026-10',months:data}:url.includes('/breakdown?')?{version:99,source_hash:'new'}:{items:[]});mount();fireEvent.change(await screen.findByLabelText('Себестоимость — октябрь 2026'),{target:{value:'225.00'}});fireEvent.click(screen.getByRole('button',{name:'Настроить Себестоимость за октябрь 2026'}));
  const dialog=await screen.findByRole('dialog',{name:'Статья P&L: Себестоимость'});await within(dialog).findByText(/Состав или версия месяца изменились/);expect((screen.getByLabelText('Себестоимость — октябрь 2026') as HTMLInputElement).value).toBe('225.00');
 });
 it('records metadata-only changes visibly and returns to the previous actual history offset',async()=>{
  const change={month:'2026-10',code:'cogs',label:'Себестоимость',before_amount:'200.00',after_amount:'200.00',before:{mode:'replace',source_note:'Акт 1',verified:true,allocation:{wb:'200.00'}},after:{mode:'replace',source_note:'Акт 2',verified:false,allocation:{ozon:'200.00'}}};
  vi.mocked(api).mockImplementation(async url=>{const offset=Number(new URL(url,'https://example.invalid').searchParams.get('offset'));return {items:Array.from({length:100},(_,index)=>({id:String(offset+index),request_key:'r',actor:'Руководитель '+(offset+index),created_at:'2026-11-13T10:00:00Z',reason:'Сверка распределения',mode:'actual',months:[{month:'2026-10',version:3}],changed_cells:1,changes:offset===0&&index===0?[change]:[]})),count:250,offset,has_more:offset<200}});
  mount(<PnlSheetHistory since="2026-08" until="2026-10" revision=""/>);fireEvent.click(screen.getByRole('button',{name:'История изменений таблицы'}));const dialog=await screen.findByRole('dialog',{name:'История изменений таблицы'});await within(dialog).findByText('Руководитель 0');expect(within(dialog).getByText(/Основание: Акт 1/).textContent).toContain('wb');expect(within(dialog).getByText(/Основание: Акт 2/).textContent).toContain('ozon');
  fireEvent.click(within(dialog).getByRole('button',{name:'Следующие изменения'}));await within(dialog).findByText('Руководитель 100');fireEvent.click(within(dialog).getByRole('button',{name:'Предыдущие изменения'}));await within(dialog).findByText('Руководитель 0');expect(vi.mocked(api).mock.calls.map(call=>call[0])).toEqual(expect.arrayContaining(['/pnl-sheet/history?since=2026-08&until=2026-10&offset=100']));
 });
});
