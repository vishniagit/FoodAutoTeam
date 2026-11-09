import {act,fireEvent,render,screen} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {AutomationHealth,type Automation,type Stage} from '../features/settings/AutomationHealth';
import {OnecStock} from '../features/settings/OnecStock';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],permissions:['integrations.write'],role_names:{head:'Руководитель'}})}));
const request=vi.mocked(api);
beforeEach(()=>{request.mockReset();});
it('separates a handler failure, the source retry and an unconfigured financial scenario',()=>{
 const automation:Automation={meaning:'Цикл не подтверждает сверку сумм.',streams:[{provider:'wb',kind:'finance',enabled:true,status:'waiting',last_success_at:'2026-11-08T10:00:00Z',next_run_at:null,retry_at:'2026-11-10T05:42:00Z',has_error:false}],modules:[{module:'pnl',label:'Финансовые отчёты',owner:'Финансы',automation:'Расчёт',href:'/finance/pnl',status:'unconfigured',result:'Нет сохранённого P&L.'}],onec_stock:{status:'overdue',last_request_at:'2026-10-29T08:26:00Z',last_received_at:'2026-10-29T08:26:00Z',snapshot_as_of:'2026-10-29',detail:'Запрос включает предпросмотры.'}};
 render(<AutomationHealth stages={[{stage:'telegram_menu',label:'Меню Telegram',status:'failed',error_code:'TELEGRAM_CONFLICT',http_status:409,last_success_at:null}]} automation={automation}/>);
 expect(screen.getByText(/другой получатель обновлений Telegram/)).toBeTruthy();
 expect(screen.getByText('Ожидание')).toBeTruthy();expect(screen.getByText('Не настроено')).toBeTruthy();
 expect(screen.getByText(/Следующая разрешённая попытка/)).toBeTruthy();
 expect(screen.getByText('Успешное получение')).toBeTruthy();expect(screen.getByText('Дата остатков')).toBeTruthy();
});
it('shows missing historical diagnostics explicitly',()=>{
 render(<AutomationHealth/>);expect(screen.getByText(/Подробные результаты ещё не записаны/)).toBeTruthy();
});
it('preserves the 1C settings draft and observed version during refresh and conflict',async()=>{
 let version=2;request.mockImplementation(async(path,method)=>{
  if(method==='PUT')throw Object.assign(new Error('Настройки изменились'),{status:409});
  return {path:'/api/integrations/onec/stock',key:null,last_load:null,freshness:{status:'unconfigured',settings:{version,warning_hours:24,task_hours:48},last_request_at:null,last_received_at:null,receipt_recorded:false,snapshot_as_of:null,detail:'Ожидается полный снимок.'}};
 });
 const client=new QueryClient({defaultOptions:{queries:{retry:false,staleTime:Infinity},mutations:{retry:false}}});
 render(<QueryClientProvider client={client}><OnecStock/></QueryClientProvider>);
 const field=await screen.findByLabelText('Предупреждать через, ч');fireEvent.change(field,{target:{value:'12'}});
 version=9;await act(()=>client.invalidateQueries({queryKey:['settings-onec-stock']}));
 expect(field).toHaveProperty('value','12');fireEvent.submit(field.closest('form')!);
 await screen.findByText('Настройки изменились');
 expect(request.mock.calls.find(([,method])=>method==='PUT')?.[2]).toEqual({version:2,warning_hours:12,task_hours:48});
});

it('retains the rate-limit reason through cooldown and connection setup until a successful run',()=>{
 const stage:Stage={stage:'telegram_menu',label:'Меню Telegram',status:'waiting',error_code:'',
  last_success_at:'2026-11-09T10:00:00Z',last_failure_at:'2026-11-09T10:01:00Z',
  last_failure_code:'TELEGRAM_RATE_LIMIT',last_failure_http_status:429,retry_after_seconds:180};
 const {rerender}=render(<AutomationHealth stages={[stage]}/>);
 expect(screen.getByRole('status').textContent).toContain('Последняя ошибка: Telegram ограничил частоту запросов');
 expect(screen.getByRole('status').textContent).toContain('код 429');expect(screen.getByRole('status').textContent).toContain('180 с');
 rerender(<AutomationHealth stages={[{...stage,status:'unconfigured',retry_after_seconds:undefined}]}/>);
 expect(screen.getByRole('status').textContent).toContain('Последняя ошибка: Telegram ограничил частоту запросов');
 rerender(<AutomationHealth stages={[{...stage,status:'succeeded',retry_after_seconds:undefined,last_success_at:'2026-11-09T10:05:00Z'}]}/>);
 expect(screen.queryByRole('status')).toBeNull();
 rerender(<AutomationHealth stages={[{...stage,status:'waiting',retry_after_seconds:undefined,last_success_at:'2026-11-09T10:05:00Z'}]}/>);
 expect(screen.queryByRole('status')).toBeNull();
});
