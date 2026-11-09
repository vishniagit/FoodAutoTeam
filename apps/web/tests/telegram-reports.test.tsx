import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {TelegramReports} from '../features/settings/TelegramReports';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({permissions:['team.write','marketplace_reports.read']})}));
vi.mock('next/navigation',()=>({usePathname:()=>'/settings/notifications/telegram',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push:vi.fn()})}));
const endpoint='/v2/settings/telegram-report';
const initial={version:2,settings:{enabled:false,targets:['a'.repeat(64)],providers:['wb','ozon'],sections:['total','channels','leaders'],top_count:5,comparison:true,show_codes:false,send_incomplete:true,title:'Продажи',period:'month_to_date',comparison_mode:'auto',frequency:'weekly',weekday:0,monthday:1,run_time:'07:00',timezone:'Europe/Moscow'},
 connection:{token_configured:true,tenant_bound:true,ready:true,destinations:[{key:'a'.repeat(64),label:'Группа …1001 · тема …7'}],setup_hint:'Токен и ID чатов хранятся на сервере.'},owner_ready:true,owner_problem:null,next_run_at:null,persisted:true,legacy_active:false};
function mount(client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})){return render(<QueryClientProvider client={client}><TelegramReports/></QueryClientProvider>)}
beforeEach(()=>vi.mocked(api).mockImplementation(async(path,method)=>{
 if(path===endpoint&&method!=='PUT')return structuredClone(initial);
 if(path===endpoint+'/history')return {items:[]};
 if(path===endpoint+'/bot')return {enabled:true,linked:false,link_ready:true,linked_label:null,expires_at:null};
 if(path===endpoint+'/bot/link')return {code:'single-use-code',command:'/link single-use-code',expires_at:new Date(Date.now()+600000).toISOString(),expires_in:600};
 if(path===endpoint+'/bot/revoke')return {linked:false};
 if(path===endpoint+'/preview')return {text:'📊 Продажи\nWB — 1 000 ₽',since:'2026-11-01',until:'2026-11-02',previous_since:'2026-10-01',previous_until:'2026-10-02',comparison_enabled:true,next_run_at:'2026-11-09T04:00:00Z',complete:false,external_messages_sent:0};
 if(path===endpoint&&method==='PUT')return {...structuredClone(initial),version:3};
 throw new Error(path);
}));
afterEach(()=>{vi.mocked(api).mockReset();vi.restoreAllMocks();vi.unstubAllGlobals()});

it('shows masked recipients and bot readiness without a token field',async()=>{
 mount();await screen.findByText('Группа …1001 · тема …7');
 expect(screen.getByText(/Токен задан на сервере/)).toBeTruthy();
 expect(screen.queryByLabelText(/Токен бота/)).toBeNull();
 expect((screen.getByLabelText('Количество продаж') as HTMLInputElement).checked).toBe(false);
 expect((screen.getByLabelText('Возвраты') as HTMLInputElement).checked).toBe(false);
 expect(screen.getByRole('button',{name:'Предпросмотр сообщения'})).toBeTruthy();
 expect(screen.queryByRole('button',{name:/Отправить сейчас/})).toBeNull();
});

it('previews draft content without saving or calling a send endpoint',async()=>{
 mount();await screen.findByLabelText('Заголовок отчёта');
 fireEvent.change(screen.getByLabelText('Заголовок отчёта'),{target:{value:'Показатели WB'}});
 fireEvent.click(screen.getByLabelText('Ozon'));
 fireEvent.click(screen.getByLabelText('Топ SKU по площадкам'));
 fireEvent.click(screen.getByLabelText('Количество продаж'));
 fireEvent.click(screen.getByLabelText('Возвраты'));
 fireEvent.click(screen.getByLabelText('Показывать сравнение с прошлым периодом'));
 fireEvent.click(screen.getByRole('button',{name:'Предпросмотр сообщения'}));
 await screen.findByLabelText('Предпросмотр отчёта Telegram');
 const call=vi.mocked(api).mock.calls.find(([path])=>path===endpoint+'/preview');
 expect(call?.[2]).toMatchObject({version:2,settings:{title:'Показатели WB',providers:['wb'],sections:['total','channels','volume','returns'],comparison:false}});
 expect(vi.mocked(api).mock.calls.filter(([path,method])=>path===endpoint&&method==='PUT')).toHaveLength(0);
 expect(vi.mocked(api).mock.calls.every(([path])=>!path.includes('/send'))).toBe(true);
 expect(screen.getByText('Это локальный предпросмотр. Сообщений в Telegram не отправлено.')).toBeTruthy();
});

it('sends an exact version and opaque recipient keys when saving schedule',async()=>{
 mount();await screen.findByLabelText('Регулярность отчёта');
 fireEvent.change(screen.getByLabelText('Регулярность отчёта'),{target:{value:'daily'}});
 fireEvent.change(screen.getByLabelText('Время отправки'),{target:{value:'08:45'}});
 fireEvent.change(screen.getByLabelText('Часовой пояс отчёта'),{target:{value:'UTC'}});
 expect(screen.queryByLabelText('День отправки')).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Сохранить настройки Telegram'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path,method])=>path===endpoint&&method==='PUT')?.[2]).toMatchObject({version:2,targets:['a'.repeat(64)],frequency:'daily',run_time:'08:45',timezone:'UTC'}));
});

it('keeps edited settings after a version conflict',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint&&method==='PUT')throw Object.assign(new Error('Настройки изменились'),{status:409});
  return original(path,method,body);
 });
 mount();await screen.findByLabelText('Заголовок отчёта');
 fireEvent.change(screen.getByLabelText('Заголовок отчёта'),{target:{value:'Этот черновик нужно сохранить'}});
 fireEvent.click(screen.getByRole('button',{name:'Сохранить настройки Telegram'}));
 await screen.findByText('Настройки изменились');
 expect((screen.getByLabelText('Заголовок отчёта') as HTMLInputElement).value).toBe('Этот черновик нужно сохранить');
 expect(screen.getByRole('link',{name:'Просмотреть актуальные данные'}).getAttribute('href')).toBe('/settings/notifications/telegram');
});

it('stops repeated saving after an unknown response',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint&&method==='PUT')throw new Error('Связь потеряна');
  return original(path,method,body);
 });
 mount();await screen.findByLabelText('Заголовок отчёта');
 fireEvent.click(screen.getByRole('button',{name:'Сохранить настройки Telegram'}));
 await screen.findByText(/Сервер мог сохранить запись/);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить настройки Telegram'}));
 expect(vi.mocked(api).mock.calls.filter(([path,method])=>path===endpoint&&method==='PUT')).toHaveLength(1);
});

it('labels unknown delivery outcomes without exposing request or chat identifiers',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint+'/history')return {items:[{id:'delivery-1',until:'2026-11-01',target_label:'Группа …1001',status:'unknown',error_code:'DELIVERY_UNKNOWN',created_at:'2026-11-02T04:00:00Z',complete:true}]};
  return original(path,method,body);
 });
 mount();await screen.findByText('Результат неизвестен');
 expect(screen.getByText(/Автоматическая повторная отправка остановлена/)).toBeTruthy();
});

it('retains monthly and comparison settings from the bot when saving an unrelated field',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint&&method!=='PUT')return {...structuredClone(initial),settings:{...initial.settings,sections:['total','channels','leaders','volume','returns'],period:'previous_month',comparison_mode:'previous_year',frequency:'monthly',monthday:31}};
  return original(path,method,body);
 });
 mount();await screen.findByLabelText('Число месяца');
 expect((screen.getByLabelText('Отчётный период') as HTMLSelectElement).value).toBe('previous_month');
 expect((screen.getByLabelText('С чем сравнивать') as HTMLSelectElement).value).toBe('previous_year');
 expect(screen.getByText(/Если такого числа в месяце нет/)).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Заголовок отчёта'),{target:{value:'Месячные продажи'}});
 fireEvent.click(screen.getByRole('button',{name:'Сохранить настройки Telegram'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.find(([path,method])=>path===endpoint&&method==='PUT')?.[2]).toMatchObject({period:'previous_month',comparison_mode:'previous_year',frequency:'monthly',monthday:31,sections:['total','channels','leaders','volume','returns'],targets:initial.settings.targets,providers:initial.settings.providers,enabled:false}));
});

it('previews full-week comparisons and actual date ranges without saving',async()=>{
 mount();await screen.findByLabelText('Отчётный период');
 fireEvent.change(screen.getByLabelText('Отчётный период'),{target:{value:'previous_week'}});
 fireEvent.change(screen.getByLabelText('С чем сравнивать'),{target:{value:'previous_period'}});
 fireEvent.click(screen.getByLabelText('Включить автоматическую отправку'));
 fireEvent.click(screen.getByRole('button',{name:'Предпросмотр сообщения'}));
 await screen.findByLabelText('Предпросмотр отчёта Telegram');
 expect(screen.getByText(/Сравнение:.*октября 2026/)).toBeTruthy();
 expect(screen.getByText(/Следующий запуск по черновику:/)).toBeTruthy();
 expect(vi.mocked(api).mock.calls.find(([path])=>path===endpoint+'/preview')?.[2]).toMatchObject({settings:{period:'previous_week',comparison_mode:'previous_period',enabled:true}});
 expect(vi.mocked(api).mock.calls.filter(([,method])=>method==='PUT')).toHaveLength(0);
 fireEvent.change(screen.getByLabelText('С чем сравнивать'),{target:{value:'previous_week'}});
 expect(screen.queryByLabelText('Предпросмотр отчёта Telegram')).toBeNull();
});

it('generates a private-chat command, supports manual copy and confirms the link without saving or sending',async()=>{
 let linked=false;
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint+'/bot')return {enabled:true,linked,link_ready:true,linked_label:linked?'Ваш личный чат':null,expires_at:linked?'2026-12-04T07:00:00Z':null};
  return original(path,method,body);
 });
 vi.stubGlobal('navigator',{clipboard:undefined});
 mount();await screen.findByRole('button',{name:'Получить код привязки'});
 fireEvent.click(screen.getByRole('button',{name:'Получить код привязки'}));
 const command=await screen.findByLabelText('Команда для личного чата');
 expect((command as HTMLInputElement).value).toBe('/link single-use-code');
 expect((command as HTMLInputElement).readOnly).toBe(true);
 expect(screen.getByText(/Не отправляйте его в группу/)).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Скопировать команду'}));
 await screen.findByText(/Выделите и скопируйте команду вручную/);
 linked=true;
 await waitFor(()=>expect((screen.getByRole('button',{name:'Проверить привязку'}) as HTMLButtonElement).disabled).toBe(false));
 fireEvent.click(screen.getByRole('button',{name:'Проверить привязку'}));
 await screen.findByText('Личный чат привязан · Ваш личный чат.');
 expect(screen.getByText(/отправьте \/reports/)).toBeTruthy();
 expect(screen.getByText(/Доступ из Telegram действует до.*Повторная привязка нужна после истечения или смены прав/)).toBeTruthy();
 await waitFor(()=>expect(screen.queryByLabelText('Команда для личного чата')).toBeNull());
 expect(vi.mocked(api).mock.calls.filter(([,method])=>method==='PUT')).toHaveLength(0);
 expect(vi.mocked(api).mock.calls.every(([path])=>!path.includes('/send')&&!path.includes('single-use-code'))).toBe(true);
});

it('revokes the bot link independently of report delivery settings',async()=>{
 let linked=true;
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint+'/bot')return {enabled:true,linked,link_ready:true,linked_label:null,expires_at:null};
  if(path===endpoint+'/bot/revoke'){linked=false;return {linked:false}}
  return original(path,method,body);
 });
 mount();await screen.findByRole('button',{name:'Отозвать доступ из Telegram'});
 fireEvent.click(screen.getByRole('button',{name:'Отозвать доступ из Telegram'}));
 await screen.findByText('Личный чат ещё не привязан.');
 expect(vi.mocked(api).mock.calls.some(([path,method])=>path===endpoint+'/bot/revoke'&&method==='POST')).toBe(true);
 expect(vi.mocked(api).mock.calls.filter(([,method])=>method==='PUT')).toHaveLength(0);
});

it('keeps legacy delivery explicit and blocks linking when the bot menu is disabled',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint+'/bot')return {enabled:false,linked:false,link_ready:false,linked_label:null,expires_at:null};
  if(path===endpoint&&method!=='PUT')return {...structuredClone(initial),version:0,persisted:false,legacy_active:true};
  return original(path,method,body);
 });
 mount();await screen.findByText(/Управление в боте ещё не включено/);
 expect(screen.queryByRole('button',{name:'Получить код привязки'})).toBeNull();
 expect(screen.getByText(/Пока действует прежняя серверная еженедельная рассылка/)).toBeTruthy();
 expect(vi.mocked(api).mock.calls.filter(([,method])=>method==='PUT'||method==='POST')).toHaveLength(0);
});

it('expires a one-time link command without keeping a usable-looking code on screen',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint+'/bot/link')return {code:'expired',command:'/link expired',expires_at:new Date(Date.now()-1000).toISOString(),expires_in:0};
  return original(path,method,body);
 });
 mount();await screen.findByRole('button',{name:'Получить код привязки'});
 fireEvent.click(screen.getByRole('button',{name:'Получить код привязки'}));
 await screen.findByText('Срок действия кода истёк. Получите новый код.');
 expect(screen.queryByLabelText('Команда для личного чата')).toBeNull();
});

it('hides the previous code if requesting its replacement has an unknown outcome',async()=>{
 let attempts=0;
 const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint+'/bot/link'&&++attempts>1)throw new Error('Ответ с новым кодом потерян');
  return original(path,method,body);
 });
 mount();await screen.findByRole('button',{name:'Получить код привязки'});
 fireEvent.click(screen.getByRole('button',{name:'Получить код привязки'}));
 await screen.findByLabelText('Команда для личного чата');
 fireEvent.click(screen.getByRole('button',{name:'Получить новый код'}));
 await screen.findByText('Ответ с новым кодом потерян');
 expect(screen.queryByLabelText('Команда для личного чата')).toBeNull();
});

it('preserves a draft on a background version change and requires approval to reload it',async()=>{
 const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});
 const latest={...structuredClone(initial),version:3,settings:{...initial.settings,title:'Из бота',comparison_mode:'previous_week'}};
 const original=vi.mocked(api).getMockImplementation()!;
 let updated=false;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint&&method!=='PUT'&&updated)return latest;
  return original(path,method,body);
 });
 mount(client);await screen.findByLabelText('Заголовок отчёта');
 fireEvent.change(screen.getByLabelText('Заголовок отчёта'),{target:{value:'Несохранённый черновик'}});
 updated=true;
 act(()=>client.setQueryData(['telegram-report-settings'],latest));
 await screen.findByText(/Настройки изменились в Telegram или другом окне/);
 expect((screen.getByLabelText('Заголовок отчёта') as HTMLInputElement).value).toBe('Несохранённый черновик');
 const confirm=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
 const before=vi.mocked(api).mock.calls.length;
 fireEvent.click(screen.getByRole('button',{name:'Обновить настройки'}));
 expect(confirm).toHaveBeenCalledOnce();
 expect(vi.mocked(api).mock.calls).toHaveLength(before);
 fireEvent.click(screen.getByRole('button',{name:'Обновить настройки'}));
 await waitFor(()=>expect((screen.getByLabelText('Заголовок отчёта') as HTMLInputElement).value).toBe('Из бота'));
 expect((screen.getByLabelText('С чем сравнивать') as HTMLSelectElement).value).toBe('previous_week');
 expect(screen.queryByText(/Настройки изменились в Telegram или другом окне/)).toBeNull();
});

it('keeps the draft if an explicit refresh fails',async()=>{
 const original=vi.mocked(api).getMockImplementation()!;
 let reads=0;
 vi.mocked(api).mockImplementation(async(path,method,body)=>{
  if(path===endpoint&&method!=='PUT'&&++reads>1)throw new Error('Обновление недоступно');
  return original(path,method,body);
 });
 mount();await screen.findByLabelText('Заголовок отчёта');
 fireEvent.change(screen.getByLabelText('Заголовок отчёта'),{target:{value:'Сохранить при ошибке чтения'}});
 vi.spyOn(window,'confirm').mockReturnValue(true);
 fireEvent.click(screen.getByRole('button',{name:'Обновить настройки'}));
 await screen.findByText('Обновление недоступно');
 expect((screen.getByLabelText('Заголовок отчёта') as HTMLInputElement).value).toBe('Сохранить при ошибке чтения');
});
