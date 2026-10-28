import {render,screen} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {AiSettings} from '../features/workspace/AiSettings';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));

describe('AI settings journal',()=>{
 it('shows runs, failures, verdicts and the last runs to the admin',async()=>{
  vi.mocked(api).mockImplementation(async url=>{
   if(url==='/v2/ai/status')return {provider_ready:true,configurable:true,daily_limit:200,used_today:2,tasks:[{code:'content_draft',label:'Черновик карточки товара',enabled:true,version:1}]};
   if(url==='/v2/ai/journal')return {days:30,tasks:[{code:'content_draft',label:'Черновик карточки товара',total:2,done:1,failed:1,accepted:0,rejected:1,median_seconds:42}],
    recent:[{id:'j2',label:'Черновик карточки товара',status:'failed',created_at:'2026-10-28T08:00:00Z',decision:null,error:'Ответ модели не прошёл проверку'},{id:'j1',label:'Черновик карточки товара',status:'done',created_at:'2026-10-28T07:00:00Z',decision:'rejected',error:null}]};
   return {};
  });
  render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><AiSettings/></QueryClientProvider>);
  expect(await screen.findByText('Журнал за 30 дней')).toBeTruthy();
  expect(screen.getByText('42 с')).toBeTruthy();
  expect(screen.getByText('Ответ модели не прошёл проверку')).toBeTruthy();
  expect(screen.getByText(/Готово · не подходит/)).toBeTruthy();
 });
});
