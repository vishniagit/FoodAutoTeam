import {useState} from 'react';
import {render,screen,fireEvent,within,waitFor} from '@testing-library/react';
import {beforeEach,describe,it,expect,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {Pnl} from '../features/finance/Pnl';
import {PnlPlanning} from '../features/finance/PnlPlanning';
import {PnlReadiness} from '../features/finance/PnlReadiness';
import {pnlFixture} from './pnl-fixtures';
import type {PnlReport,PnlRow,PnlPeriod} from '../features/finance/pnl';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams('month=2026-10'),usePathname:()=>'/finance/pnl/manual',useRouter:()=>({push:vi.fn()})}));
let current:PnlReport;
const client=()=>new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});
function mount(view:'manual'|'plan'|'period'='manual'){return render(<QueryClientProvider client={client()}><Pnl view={view}/></QueryClientProvider>)}
function planning(){function Harness(){const [value,setValue]=useState(current);return <PnlPlanning data={value} saved={setValue}/>};return render(<QueryClientProvider client={client()}><Harness/></QueryClientProvider>)}
async function all(){await screen.findByRole('heading',{name:'Отчёт за месяц'});fireEvent.change(screen.getByLabelText('Статус статей'),{target:{value:'all'}})}
const input=(name='Себестоимость')=>screen.getByLabelText(name+' — ручная сумма, ₽ за месяц') as HTMLInputElement;
const save=()=>fireEvent.submit(document.getElementById('pnl-month-form')!);
const writes=()=>vi.mocked(api).mock.calls.filter(call=>call[1]==='PUT');
const pasted=(node:Element,text:string)=>fireEvent.paste(node,{clipboardData:{getData:()=>text}});
beforeEach(()=>{current=pnlFixture();vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(url,method)=>url==='/pnl/articles'?{items:[],parents:[]}:url.endsWith('/changes')?{items:[]}:method==='PUT'?{...current,version:current.version+1}:current)});

describe('manual P&L draft workbench',()=>{
 it('shows exact draft totals immediately, preserves source and requires explicit save',async()=>{
  mount();await all();const field=input();field.focus();fireEvent.change(field,{target:{value:'245,67'}});
  const total=document.querySelector('[data-pnl-total="gross_profit"]')!;
  expect(total.textContent).toMatch(/754,45/);expect(writes()).toHaveLength(0);expect(document.activeElement).toBe(field);
  const card=screen.getByRole('complementary',{name:'Статья: Себестоимость'});expect(within(card).getByText('Отчёт площадки')).toBeTruthy();
  expect(within(card).getAllByText('Из системы').length).toBeGreaterThan(0);expect(input().value).toBe('245,67');
  fireEvent.keyDown(field,{key:'Enter'});await waitFor(()=>expect(document.activeElement).toBe(screen.getByLabelText('Себестоимость — документ или основание')));expect(writes()).toHaveLength(0);
 });
 it('keeps a changed-source manual total until explicit current-proof confirmation',async()=>{
  Object.assign(current.rows[0],{amount:'900.03',complete:false,manual_stale:true,manual:{mode:'replace',amount:'900.03',source_note:'Акт бухгалтера',verified:true,source_proof:'old-source'}});
  mount();await all();fireEvent.click(screen.getByRole('button',{name:'Основание: Продажи'}));
  expect(input('Продажи').value).toBe('900.03');expect((screen.getByLabelText('Сумма проверена по указанному источнику') as HTMLInputElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Оставить итог и подтвердить'}));save();await waitFor(()=>expect(writes()).toHaveLength(1));
  const body=writes()[0][2] as {lines:{code:string;source_proof:string;amount:string;verified:boolean}[]};
  expect(body.lines.find(line=>line.code==='sales')).toMatchObject({amount:'900.03',verified:true,source_proof:'current-sales'});
 });
 it('returns to the source only after the user chooses that action',async()=>{
  Object.assign(current.rows[0],{amount:'900.03',complete:false,manual_stale:true,manual:{mode:'add',amount:'-100.09',source_note:'Поправка',verified:true,source_proof:'old-source'}});
  mount();await all();fireEvent.click(screen.getByRole('button',{name:'Основание: Продажи'}));fireEvent.click(screen.getByRole('button',{name:'Использовать источник'}));
  expect(input('Продажи').value).toBe('');expect(writes()).toHaveLength(0);expect(document.querySelector('[data-pnl-code="sales"]')!.textContent).toMatch(/1.*000,12/);
 });
 it('previews range paste and requires review before replacing an existing manual total',async()=>{
  Object.assign(current.rows[1],{manual:{mode:'replace',amount:'200.01',source_note:'Акт',verified:true,source_proof:'current-cogs'}});
  mount();await all();pasted(input(),'50,01\tНовый акт\n0\tНалоги проверены');
  const dialog=await screen.findByRole('dialog',{name:'Предпросмотр диапазона'}),apply=within(dialog).getByRole('button',{name:'Перенести в черновик: 2'}) as HTMLButtonElement;
  expect(apply.disabled).toBe(true);expect(input().value).toBe('200.01');fireEvent.click(within(dialog).getByLabelText('Я проверил замену существующих ручных сумм'));fireEvent.click(apply);
  expect(input().value).toBe('50.01');expect(input('Налоги').value).toBe('0');expect(writes()).toHaveLength(0);
 });
 it('keeps a dirty draft through a newer server version and blocks a stale save',async()=>{
  mount();await all();fireEvent.change(input(),{target:{value:'245.67'}});current={...current,version:3,source_hash:'new'};
  fireEvent.click(screen.getByRole('button',{name:'Обновить данные'}));await screen.findByText('На сервере изменились данные. Ваш ввод сохранён в таблице.');
  expect(input().value).toBe('245.67');expect((screen.getByRole('button',{name:'Сохранить и пересчитать'}) as HTMLButtonElement).disabled).toBe(true);save();expect(writes()).toHaveLength(0);
 });
 it('preserves the amount and blocks blind retry after an uncertain save',async()=>{
  vi.mocked(api).mockImplementation(async(_url,method)=>{if(method==='PUT')throw Object.assign(new Error('Ответ сервера потерян'),{status:503});return current});
  mount();await all();fireEvent.change(input(),{target:{value:'245.67'}});fireEvent.change(screen.getByLabelText('Себестоимость — документ или основание'),{target:{value:'Акт склада'}});save();
  await screen.findByText('Ответ сервера потерян');expect(input().value).toBe('245.67');fireEvent.change(input(),{target:{value:'999'}});expect(input().value).toBe('245.67');save();expect(writes()).toHaveLength(1);
 });
 it('loads manual change history on demand and limits the card to its article',async()=>{
  vi.mocked(api).mockImplementation(async(url)=>url.endsWith('/changes')?{items:[{id:'change',version:2,created_at:'2026-11-01T12:00:00Z',actor:'Руководитель',changes:[{code:'cogs',before:null,after:{mode:'replace',amount:'200.01',source_note:'Акт склада',verified:true}},{code:'sales',before:null,after:'Другой доход'}]}]}:current);
  mount();await all();fireEvent.click(screen.getByRole('button',{name:'Основание: Себестоимость'}));expect(vi.mocked(api).mock.calls.some(call=>call[0].endsWith('/changes'))).toBe(false);
  fireEvent.click(screen.getByText('История статьи'));const card=screen.getByRole('complementary');expect(await within(card).findByText(/Стало:.*Акт склада/)).toBeTruthy();expect(within(card).queryByText(/Другой доход/)).toBeNull();
 });
});

describe('file import preview',()=>{
 it('sends XLSX only to preview, then applies exact unverified draft values',async()=>{
  vi.mocked(api).mockImplementation(async(url)=>url.endsWith('/import-preview')?{file_name:'october.xlsx',errors:[],rows:[{code:'cogs',label:'Себестоимость',amount:'245.67',source_note:'Акт Excel',error:null}]}:url==='/pnl/articles'?{items:[],parents:[]}:current);
  mount();await all();fireEvent.click(screen.getByRole('button',{name:'Вставить из Excel'}));const dialog=await screen.findByRole('dialog',{name:'Вставка сумм из таблицы'});
  fireEvent.change(within(dialog).getByLabelText('Или файл XLSX / CSV'),{target:{files:[new File(['workbook'],'october.xlsx')]}});
  fireEvent.click(await within(dialog).findByRole('button',{name:'Перенести в форму: 1'}));
  expect(input().value).toBe('245.67');expect(writes()).toHaveLength(0);
  expect(vi.mocked(api).mock.calls.find(call=>call[1]==='POST')).toEqual(['/pnl/2026-10/import-preview','POST',{file_name:'october.xlsx',content_base64:'d29ya2Jvb2s='}]);
  fireEvent.click(screen.getByRole('button',{name:'Основание: Себестоимость'}));expect((screen.getByLabelText('Сумма проверена по указанному источнику') as HTMLInputElement).checked).toBe(false);
 });
 it('matches an own article code and requires review of an existing own amount',async()=>{
  const custom:PnlRow={...current.rows[1],code:'custom:certificate',label:'Сертификация',parent_code:'cogs',contributing:true,custom:{article_id:'certificate',catalog_version:1,name:'Сертификация',parent_code:'cogs',group:'goods',sign:-1,effect:'additional',amount:'10.00',source_note:'Старый акт',verified:true,source_proof:'custom-cogs'}};
  current.rows.push(custom);vi.mocked(api).mockImplementation(async(url)=>url==='/pnl/articles'?{items:[{id:'certificate',name:'Сертификация',active:true,parent_code:'cogs',version:1}],parents:[]}:current);
  mount();await all();fireEvent.click(screen.getByRole('button',{name:'Вставить из Excel'}));const dialog=await screen.findByRole('dialog',{name:'Вставка сумм из таблицы'});
  fireEvent.change(within(dialog).getByLabelText('Строки таблицы'),{target:{value:'custom:certificate\t12,01\tНовый акт'}});
  const apply=await within(dialog).findByRole('button',{name:'Перенести в форму: 1'});expect((apply as HTMLButtonElement).disabled).toBe(true);fireEvent.click(within(dialog).getByLabelText('Я проверил замену существующих ручных сумм'));fireEvent.click(apply);
  expect(input('Сертификация').value).toBe('12.01');expect(writes()).toHaveLength(0);
 });
 it('keeps the existing draft after a rejected file and never applies a late preview',async()=>{
  let resolve!:(value:unknown)=>void;vi.mocked(api).mockImplementation(async(url)=>url.endsWith('/import-preview')?new Promise(done=>{resolve=done}):url==='/pnl/articles'?{items:[],parents:[]}:current);
  mount();await all();fireEvent.change(input(),{target:{value:'77.01'}});fireEvent.click(screen.getByRole('button',{name:'Вставить из Excel'}));const dialog=await screen.findByRole('dialog',{name:'Вставка сумм из таблицы'});
  fireEvent.change(within(dialog).getByLabelText('Или файл XLSX / CSV'),{target:{files:[new File(['old'],'old.xlsx')]}});await waitFor(()=>expect(resolve).toBeTruthy());
  fireEvent.change(within(dialog).getByLabelText('Строки таблицы'),{target:{value:'Налоги\t0\tАкт'}});resolve({file_name:'old.xlsx',errors:[],rows:[{code:'cogs',label:'Себестоимость',amount:'999.00',source_note:'Старый файл',error:null}]});
  await waitFor(()=>expect(within(dialog).queryByText('Старый файл')).toBeNull());expect(input().value).toBe('77.01');expect(writes()).toHaveLength(0);
 });
});

describe('fixed budget, forecast and head approval',()=>{
 it('preserves an approved base while editing the working plan',async()=>{
  planning();fireEvent.change(screen.getByLabelText('Продажи'),{target:{value:'1400,01'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить план'}));await screen.findByText('План сохранён.');
  expect(writes()[0]).toEqual(['/pnl/2026-10/budget','PUT',{budget_version:3,lines:[{code:'sales',amount:'1400.01'},{code:'cogs',amount:'250.00'}]}]);
  expect(screen.getByText(/Утверждённый план: версия 1/)).toBeTruthy();expect(screen.getByText(/Утверждённый план: версия 1.*Утверждено руководителем/)).toBeTruthy();
 });
 it('requires head authority and explicit reason to approve the observed budget version',async()=>{
  vi.mocked(api).mockImplementation(async()=>current);planning();fireEvent.click(screen.getByRole('button',{name:'Утвердить базовый план'}));const dialog=screen.getByRole('dialog',{name:'Утверждение базового плана'});
  fireEvent.change(within(dialog).getByLabelText('Основание утверждения'),{target:{value:'Бюджет принят'}});fireEvent.click(within(dialog).getByRole('button',{name:'Подтвердить утверждение плана'}));await screen.findByText('Базовый план утверждён.');
  expect(vi.mocked(api).mock.calls.find(call=>call[1]==='POST')).toEqual(['/pnl/2026-10/budget/approve','POST',{budget_version:3,reason:'Бюджет принят'}]);
 });
 it('keeps a failed forecast draft and sends its separate version and reason',async()=>{
  vi.mocked(api).mockImplementation(async(url,method)=>{if(method==='PUT')throw Object.assign(new Error('Прогноз уже изменён'),{status:409});return current});
  planning();fireEvent.click(screen.getByRole('button',{name:'Актуальный прогноз'}));fireEvent.change(screen.getByLabelText('Продажи'),{target:{value:'1500.05'}});fireEvent.change(screen.getByLabelText('Причина изменения прогноза'),{target:{value:'Изменился спрос'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить прогноз'}));
  await screen.findByText('Прогноз уже изменён');expect((screen.getByLabelText('Продажи') as HTMLInputElement).value).toBe('1500.05');expect(writes()[0]).toEqual(['/pnl/2026-10/forecast','PUT',{version:4,source_proof:'forecast-proof',reason:'Изменился спрос',lines:[{code:'sales',amount:'1500.05'}]}]);
 });
 it('does not grant closure or budget approval from finance.write alone',async()=>{
  current.can_transition=false;planning();expect(screen.queryByRole('button',{name:'Утвердить базовый план'})).toBeNull();
 });
 it('does not let a financial editor close a ready month',()=>{
  current.can_transition=false;current.can_close=true;render(<QueryClientProvider client={client()}><PnlReadiness data={current} saved={()=>{}}/></QueryClientProvider>);expect(screen.queryByRole('button',{name:'Закрыть месяц'})).toBeNull();expect(screen.getByText('Закрытие и корректировку месяца подтверждает руководитель.')).toBeTruthy();
 });
 it('blocks switching away from a dirty plan when the user cancels discard',()=>{
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);planning();fireEvent.change(screen.getByLabelText('Продажи'),{target:{value:'1500.05'}});fireEvent.click(screen.getByRole('button',{name:'Актуальный прогноз'}));expect(screen.getByRole('heading',{name:'План на месяц'})).toBeTruthy();expect((screen.getByLabelText('Продажи') as HTMLInputElement).value).toBe('1500.05');expect(confirm).toHaveBeenCalledOnce();confirm.mockRestore();
 });
});

it('shows separate dynamic plan/forecast measures without changing the fact export',async()=>{
 const value:PnlPeriod={since:'2026-08',until:'2026-10',months:[{month:'2026-10',status:'draft',can_close:false,rows:{sales:{amount:'100.01',complete:false,plan:'110.02',forecast:'120.03'}},totals:{net_profit:{amount:null,draft_amount:'100.01',known_count:1,complete:false,plan:'110.02',forecast:'120.03'}}}],rows:[{code:'sales',label:'Продажи',sign:1,group:'revenue'}],stages:[{key:'net_profit',label:'Чистая прибыль'}],total:{rows:{sales:{amount:'100.01',complete:false,plan:'110.02',forecast:'120.03'}},totals:{net_profit:{amount:null,draft_amount:'100.01',known_count:1,complete:false,plan:'110.02',forecast:'120.03'}}}};
 vi.mocked(api).mockResolvedValue(value);mount('period');await screen.findByRole('heading',{name:'Динамика по месяцам'});fireEvent.change(screen.getByLabelText('Показатель динамики'),{target:{value:'forecast'}});expect(screen.getAllByText(/120,03/).length).toBeGreaterThan(0);expect(screen.getByRole('link',{name:'Скачать факт Excel'}).getAttribute('href')).toContain('/pnl/period/export.xlsx');fireEvent.change(screen.getByLabelText('Показатель динамики'),{target:{value:'fact'}});expect(screen.queryByText(/120,03/)).toBeNull();
});

it('moves between visible amount cells with arrow keys without saving',async()=>{
 mount();await all();const cost=input();cost.focus();fireEvent.keyDown(cost,{key:'ArrowDown'});expect(document.activeElement).toBe(input('Налоги'));fireEvent.keyDown(input('Налоги'),{key:'ArrowUp'});expect(document.activeElement).toBe(cost);expect(writes()).toHaveLength(0);
});

it('reviews every month before replacing manual values and stops after an uncertain partial result',async()=>{
 Object.assign(current.rows[2],{manual:{mode:'replace',amount:'10.00',source_note:'Прежняя декларация',verified:true,source_proof:'current-taxes'},amount:'10.00',complete:true});
 vi.mocked(api).mockImplementation(async(url,method)=>{if(method==='PUT')throw Object.assign(new Error('Соединение потеряно'),{status:503});return {...current,month:url.startsWith('/pnl/2026-')?url.slice(5):current.month}});
 mount();await all();fireEvent.click(screen.getByRole('button',{name:'За несколько месяцев'}));const dialog=screen.getByRole('dialog',{name:'Сумма за несколько месяцев'});
 fireEvent.change(within(dialog).getByLabelText('Сумма за каждый месяц, ₽'),{target:{value:'15.01'}});fireEvent.change(within(dialog).getByLabelText('Документ или основание'),{target:{value:'Новая декларация'}});fireEvent.click(within(dialog).getByRole('button',{name:'Проверить месяцы'}));
 const apply=await within(dialog).findByRole('button',{name:'Сохранить в 3 мес.'});expect(writes()).toHaveLength(0);expect((apply as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(within(dialog).getByLabelText('Я проверил замену существующих ручных сумм'));fireEvent.click(apply);await within(dialog).findByText(/Результат записи одного месяца неизвестен/);expect(writes()).toHaveLength(1);expect((apply as HTMLButtonElement).disabled).toBe(true);fireEvent.click(apply);expect(writes()).toHaveLength(1);
});

it('blocks repeated forecast writes after an unknown result while preserving reason and exact sum',async()=>{
 vi.mocked(api).mockImplementation(async(_url,method)=>{if(method==='PUT')throw Object.assign(new Error('Прогноз: нет ответа'),{status:503});return current});
 planning();fireEvent.click(screen.getByRole('button',{name:'Актуальный прогноз'}));fireEvent.change(screen.getByLabelText('Продажи'),{target:{value:'1500.01'}});fireEvent.change(screen.getByLabelText('Причина изменения прогноза'),{target:{value:'Пересмотр спроса'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить прогноз'}));await screen.findByText('Прогноз: нет ответа');
 expect((screen.getByLabelText('Продажи') as HTMLInputElement).value).toBe('1500.01');expect((screen.getByLabelText('Причина изменения прогноза') as HTMLTextAreaElement).value).toBe('Пересмотр спроса');fireEvent.submit(screen.getByRole('form',{name:'Прогноз P&L'}));expect(writes()).toHaveLength(1);
});

it('renders a closed fact snapshot without recomputing its rows from current draft rules',async()=>{
 current.status='closed';current.rows[1]={...current.rows[1],amount:'199.99',manual:{mode:'replace',amount:'200.01',source_note:'Зафиксированный документ',verified:true,source_proof:'snapshot-proof'}};
 mount();await all();const row=document.querySelector('[data-pnl-code="cogs"]')!;expect(within(row as HTMLElement).getByRole('button',{name:'Выкладка: Себестоимость'}).textContent).toMatch(/199,99/);expect(input().disabled).toBe(true);expect(writes()).toHaveLength(0);
});

it('shows commitments and copies automatic full-month values only into the forecast draft',async()=>{
 current.forecast={...current.forecast!,stale:true,source_proof:'old-proof',automatic_lines:{sales:'1000.12',cogs:'240.01'},commitments:{cogs:'40.00'},effective_lines:{sales:'1300.00',cogs:'240.01'}};
 planning();fireEvent.click(screen.getByRole('button',{name:'Актуальный прогноз'}));expect(screen.getByRole('region',{name:'Основания прогноза'}).textContent).toMatch(/40,00/);expect((screen.getByLabelText('Продажи') as HTMLInputElement).value).toBe('1300.00');
 fireEvent.click(screen.getByRole('button',{name:'Подставить факт и согласованные заявки'}));expect((screen.getByLabelText('Продажи') as HTMLInputElement).value).toBe('1000.12');expect((screen.getByLabelText('− Себестоимость') as HTMLInputElement).value).toBe('240.01');expect(writes()).toHaveLength(0);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить прогноз'}));await waitFor(()=>expect(writes()).toHaveLength(1));expect(writes()[0][2]).toMatchObject({version:4,source_proof:'forecast-proof',lines:[{code:'sales',amount:'1000.12'},{code:'cogs',amount:'240.01'}]});
});

it('requires explicit review of a saved stale forecast while allowing its own sums to be kept',async()=>{
 current.forecast={...current.forecast!,stale:true,source_proof:'previous-source',automatic_lines:{sales:'1000.12'},commitments:{}};
 planning();fireEvent.click(screen.getByRole('button',{name:'Актуальный прогноз'}));fireEvent.change(screen.getByLabelText('Причина изменения прогноза'),{target:{value:'Оставляю свою оценку'}});expect((screen.getByRole('button',{name:'Сохранить прогноз'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Сверил, оставить мой прогноз'}));expect((screen.getByLabelText('Продажи') as HTMLInputElement).value).toBe('1300.00');fireEvent.click(screen.getByRole('button',{name:'Сохранить прогноз'}));await waitFor(()=>expect(writes()).toHaveLength(1));expect(writes()[0][2]).toMatchObject({source_proof:'forecast-proof',lines:[{code:'sales',amount:'1300.00'}]});
});

it('preserves an edited forecast when a new commitment changes the source proof without changing its version',async()=>{
 current.forecast={...current.forecast!,automatic_lines:{sales:'1000.12',cogs:'200.01'},commitments:{}};
 function Harness(){const [data,setData]=useState(current);return <><button onClick={()=>setData(value=>({...value,forecast:{...value.forecast!,stale:true,current_source_proof:'new-commitment-proof',automatic_lines:{sales:'1000.12',cogs:'240.01'},commitments:{cogs:'40.00'}}}))}>Новая согласованная заявка</button><PnlPlanning data={data} saved={setData}/></>}
 render(<QueryClientProvider client={client()}><Harness/></QueryClientProvider>);fireEvent.click(screen.getByRole('button',{name:'Актуальный прогноз'}));fireEvent.change(screen.getByLabelText('Продажи'),{target:{value:'1500.01'}});fireEvent.change(screen.getByLabelText('Причина изменения прогноза'),{target:{value:'Проверка новых обязательств'}});fireEvent.click(screen.getByRole('button',{name:'Новая согласованная заявка'}));
 expect((screen.getByLabelText('Продажи') as HTMLInputElement).value).toBe('1500.01');expect((screen.getByRole('button',{name:'Сохранить прогноз'}) as HTMLButtonElement).disabled).toBe(true);fireEvent.click(screen.getByRole('button',{name:'Сверил, оставить мой прогноз'}));fireEvent.click(screen.getByRole('button',{name:'Сохранить прогноз'}));await waitFor(()=>expect(writes()).toHaveLength(1));expect(writes()[0][2]).toMatchObject({version:4,source_proof:'new-commitment-proof',lines:[{code:'sales',amount:'1500.01'}]});
});
