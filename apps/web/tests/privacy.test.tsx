import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {AssistantToolsWorkspace} from '../components/AssistantToolsWorkspace';
import {RequestMetricsWorkspace} from '../components/RequestMetricsWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const mockedApi=vi.mocked(api);
const user=(permissions:string[]):User=>({roles:['head'],permissions,role_names:{head:'Руководитель'},demo:false});
const first=user(['tasks.read','catalog.read','audit.read']);
const second=user(['tasks.read','audit.read']);
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
function metrics(count:number){return {since:'2026-10-06T00:00:00Z',as_of:'2026-10-06T01:00:00Z',no_data:false,recorded_requests:count,errors:0,rate_limited:0,latency_mean_ms:10,latency_clamped:0,dropped_requests:0,process_series_limit:1000,latency_buckets:[{upper_bound_ms:5,count:0},{upper_bound_ms:null,count}],series:[]};}
const knowledgeResult={trace_id:'trace',steps:[{tool:'knowledge',count:1,result:{no_data:false,items:[{document_id:'doc',version_id:'version',document_title:'Правила приёмки',document_code:'receipt',revision:2,section_key:'intro',section_title:'Проверка',source_ref:'manual:guide',stale:false,excerpt:{text:'<img src=x onerror=alert(1)> товар',truncated_before:false,truncated_after:false}}]}}]};

beforeEach(()=>{mockedApi.mockReset();});

describe('Доступ и приватность рабочих результатов',()=>{
 it('не предлагает инструмент каталога без соответствующего права',async()=>{
  mockedApi.mockResolvedValue([]);
  render(<AssistantToolsWorkspace user={second}/>);
  expect(screen.queryByLabelText('Поиск в каталоге')).toBeNull();
  expect(screen.getByLabelText('Сводка моих доступных задач')).toBeTruthy();
  await waitFor(()=>expect(mockedApi).toHaveBeenCalledWith('/assistant-tools/history'));
 });

 it('показывает цитату как текст и повторно проверяет доступ при открытии',async()=>{
  mockedApi.mockImplementation(async(path)=>{if(path==='/assistant-tools/run')return knowledgeResult;if(path.startsWith('/knowledge/'))throw new Error('Документ больше недоступен');return [];});
  const {container}=render(<AssistantToolsWorkspace user={first}/>);
  fireEvent.click(screen.getByLabelText('Сводка моих доступных задач'));
  fireEvent.click(screen.getByLabelText('Поиск в базе знаний'));
  fireEvent.change(screen.getByLabelText('Слова для поиска'),{target:{value:'товар'}});
  fireEvent.click(screen.getByRole('button',{name:'Запустить выбранные инструменты'}));
  expect(await screen.findByText('<img src=x onerror=alert(1)> товар')).toBeTruthy();
  expect(container.querySelector('img')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Открыть цитируемый раздел'}));
  expect(await screen.findByRole('alert')).toHaveProperty('textContent','Документ больше недоступен');
  expect(mockedApi).toHaveBeenCalledWith('/knowledge/doc/versions/version');
 });

 it('игнорирует результат цепочки прежнего пользователя после смены сессии',async()=>{
  const pending=deferred<unknown>();
  mockedApi.mockImplementation(path=>path==='/assistant-tools/run'?pending.promise:Promise.resolve([]));
  const view=render(<AssistantToolsWorkspace user={first}/>);
  fireEvent.click(screen.getByRole('button',{name:'Запустить выбранные инструменты'}));
  await waitFor(()=>expect(mockedApi).toHaveBeenCalledWith('/assistant-tools/run','POST',expect.anything()));
  view.rerender(<AssistantToolsWorkspace user={second}/>);
  await act(async()=>{pending.resolve(knowledgeResult);});
  expect(screen.queryByText('Правила приёмки · Проверка')).toBeNull();
  expect(screen.queryByText('<img src=x onerror=alert(1)> товар')).toBeNull();
 });

 it('не возвращает метрики прежней организации из запоздалого обновления',async()=>{
  const pending=deferred<unknown>();
  mockedApi.mockResolvedValueOnce(metrics(123)).mockReturnValueOnce(pending.promise).mockResolvedValueOnce(metrics(7));
  const view=render(<RequestMetricsWorkspace user={first}/>);
  expect(await screen.findAllByText('123')).toHaveLength(2);
  fireEvent.click(screen.getByRole('button',{name:'Обновить'}));
  view.rerender(<RequestMetricsWorkspace user={second}/>);
  expect(await screen.findAllByText('7')).toHaveLength(2);
  await act(async()=>{pending.resolve(metrics(999));});
  expect(screen.queryAllByText('999')).toHaveLength(0);
  expect(screen.getAllByText('7')).toHaveLength(2);
 });

 it('очищает открытый документ при смене пользователя и игнорирует поздний ответ',async()=>{
  const pending=deferred<unknown>();
  mockedApi.mockImplementation(path=>path==='/assistant-tools/run'?Promise.resolve(knowledgeResult):path.startsWith('/knowledge/')?pending.promise:Promise.resolve([]));
  const view=render(<AssistantToolsWorkspace user={first}/>);
  fireEvent.click(screen.getByLabelText('Сводка моих доступных задач'));
  fireEvent.click(screen.getByLabelText('Поиск в базе знаний'));
  fireEvent.change(screen.getByLabelText('Слова для поиска'),{target:{value:'товар'}});
  fireEvent.click(screen.getByRole('button',{name:'Запустить выбранные инструменты'}));
  fireEvent.click(await screen.findByRole('button',{name:'Открыть цитируемый раздел'}));
  view.rerender(<AssistantToolsWorkspace user={second}/>);
  await act(async()=>{pending.resolve({content:{title:'Секретный документ прежней сессии',revision:2,sections:[{key:'intro',title:'Раздел',text:'Приватные сведения'}]},state:{current:true,stale:false,archived:false}});});
  expect(screen.queryByText('Приватные сведения')).toBeNull();
  expect(screen.queryByText('Секретный документ прежней сессии · редакция 2')).toBeNull();
 });
});
