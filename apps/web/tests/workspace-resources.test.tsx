import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {AttachmentsWorkspace} from '../components/AttachmentsWorkspace';
import {ContentQualityWorkspace} from '../components/ContentQualityWorkspace';
import {CRMWorkspace} from '../components/CRMWorkspace';
import {AIGatewayWorkspace} from '../components/AIGatewayWorkspace';
import type {User} from '../lib/types';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const mockedApi=vi.mocked(api);
const head:User={roles:['head'],permissions:['suppliers.read','suppliers.write','crm.read','crm.write'],role_names:{head:'Руководитель'},demo:false};
const other:User={...head,roles:['buyer'],permissions:['suppliers.read']};
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
const quality=(field:string)=>({card_version:1,policy_version:1,policy_enabled:true,ready:false,blocks_approval:true,issues:[{field,message:'Требует исправления'}],unverified_attributes:[],moderation:null});
const attachment={id:'file',file_name:'private.txt',mime_type:'text/plain',size:100,sha256:'a'.repeat(64),note:'Протокол',creator:'buyer',created_at:'2026-10-06T00:00:00Z',object_version:1};

beforeEach(()=>{mockedApi.mockReset();});
afterEach(()=>{vi.unstubAllGlobals();});

describe('Смена ресурса внутри рабочих разделов',()=>{
 it('отбрасывает результат проверки ранее выбранной карточки',async()=>{
  const old=deferred<unknown>();
  mockedApi.mockImplementation(path=>path==='/content-cards'?Promise.resolve([{id:'a',title:'Первый',channel:'WB',version:1,status:'draft'},{id:'b',title:'Второй',channel:'WB',version:1,status:'draft'}]):path==='/content-quality/requirements'?Promise.resolve({rows:[],fact_sources:[]}):path.endsWith('/a')?old.promise:Promise.resolve(quality('Ошибка второго товара')));
  render(<ContentQualityWorkspace user={head} notify={vi.fn()}/>);
  await screen.findByRole('option',{name:'WB · Первый · v1'});
  fireEvent.change(screen.getByLabelText('Карточка'),{target:{value:'a'}});
  await waitFor(()=>expect(mockedApi).toHaveBeenCalledWith('/content-quality/cards/a'));
  fireEvent.change(screen.getByLabelText('Карточка'),{target:{value:'b'}});
  expect(await screen.findByText('Ошибка второго товара:')).toBeTruthy();
  await act(async()=>{old.resolve(quality('Приватная ошибка первого товара'));});
  expect(screen.queryByText('Приватная ошибка первого товара:')).toBeNull();
  expect(screen.getByText('Ошибка второго товара:')).toBeTruthy();
 });

 it('не скачивает ответ старого объекта после смены карточки',async()=>{
  const pending=deferred<unknown>();const fetchMock=vi.fn(()=>pending.promise);const createURL=vi.fn(()=> 'blob:private');
  vi.stubGlobal('fetch',fetchMock);
  vi.stubGlobal('URL',new Proxy(URL,{get(target,property,receiver){if(property==='createObjectURL')return createURL;if(property==='revokeObjectURL')return vi.fn();return Reflect.get(target,property,receiver);}}));
  mockedApi.mockImplementation(path=>Promise.resolve({object_version:1,storage:'database_local',can_upload:false,attachments:path.endsWith('/a')?[attachment]:[]}));
  const view=render(<AttachmentsWorkspace user={head} objectType="contract" objectId="a" objectVersion={1}/>);
  fireEvent.click(await screen.findByRole('button',{name:'private.txt'}));
  expect(fetchMock).toHaveBeenCalledWith('/api/attachments/file/download',{cache:'no-store'});
  view.rerender(<AttachmentsWorkspace user={head} objectType="contract" objectId="b" objectVersion={1}/>);
  await act(async()=>{pending.resolve({ok:true,blob:async()=>new Blob(['private'])});});
  expect(createURL).not.toHaveBeenCalled();
  expect(screen.queryByRole('button',{name:'private.txt'})).toBeNull();
 });

 it('очищает вложения и запрещает старые элементы управления после смены пользователя',async()=>{
  mockedApi.mockResolvedValueOnce({object_version:1,storage:'database_local',can_upload:true,attachments:[attachment]}).mockResolvedValueOnce({object_version:1,storage:'database_local',can_upload:false,attachments:[]});
  const view=render(<AttachmentsWorkspace user={head} objectType="contract" objectId="a" objectVersion={1}/>);
  expect(await screen.findByRole('button',{name:'Добавить вложение'})).toBeTruthy();
  view.rerender(<AttachmentsWorkspace user={other} objectType="contract" objectId="a" objectVersion={1}/>);
  await waitFor(()=>expect(screen.queryByRole('button',{name:'private.txt'})).toBeNull());
  expect(screen.queryByRole('button',{name:'Добавить вложение'})).toBeNull();
 });

 it('не смешивает истории двух последовательно открытых сделок',async()=>{
  const first=deferred<unknown>();const second=deferred<unknown>();
  const deals=['a','b'].map(id=>({id,customer_id:'customer',customer_name:'Компания',title:'Сделка '+id,amount:'100',owner_role:'product_manager',assignee_id:null,assignee_name:null,expected_on:'2026-10-06',stage:'new',loss_reason:'',version:1,can_update:false}));
  mockedApi.mockImplementation(path=>path.startsWith('/crm/deals-page?')?Promise.resolve({items:deals,has_more:false,next_cursor:null,as_of:'2026-10-06T00:00:00Z'}):path==='/crm/deals-report'?Promise.resolve({total:2,open_amount:'200',won_amount:'0',stages:[],unknown_stage_count:0,as_of:'2026-10-06T00:00:00Z'}):path==='/crm/deals/a'?Promise.resolve(deals[0]):path==='/crm/deals/b'?Promise.resolve(deals[1]):path.includes('/a/')?first.promise:second.promise);
  render(<CRMWorkspace user={head} notify={vi.fn()} onChange={async()=>{}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Действия сделки: Сделка a'}));
  fireEvent.click(screen.getByRole('button',{name:'История'}));fireEvent.click(screen.getByRole('button',{name:'Закрыть окно'}));
  fireEvent.click(screen.getByRole('button',{name:'Действия сделки: Сделка b'}));fireEvent.click(screen.getByRole('button',{name:'История'}));
  await act(async()=>{second.resolve({items:[{id:'note-b',kind:'note',text_excerpt:'История второй сделки',created_at:'2026-10-06T00:00:00Z',task_status:null,task_visibility:'none'}],has_more:false,next_cursor:null,as_of:'2026-10-06T00:00:00Z'});});
  expect(within(screen.getByRole('dialog',{name:'Сделка b'})).getByText('История второй сделки')).toBeTruthy();
  await act(async()=>{first.resolve({items:[{id:'note-a',kind:'note',text_excerpt:'Приватная история первой сделки',created_at:'2026-10-06T00:00:00Z',task_status:null,task_visibility:'none'}],has_more:false,next_cursor:null,as_of:'2026-10-06T00:00:00Z'});});
  expect(screen.queryByText('Приватная история первой сделки')).toBeNull();
  expect(screen.getByText('История второй сделки')).toBeTruthy();
 });

 it('не показывает разрешение прежнего AI-маршрута после выбора другого класса данных',async()=>{
  const pending=deferred<unknown>();
  mockedApi.mockImplementation(path=>path==='/ai-gateway/protocol-check'?pending.promise:path==='/prompts/tasks'?Promise.resolve([{task_code:'review_tagging',title:'Отзывы'}]):Promise.resolve({month:'2026-10',current_user_key:'u',budget_users:[],budgets:[],calls:[],routes:[{task_code:'review_tagging',data_class:'public',version:1,enabled:true,timeout_seconds:'10.00',retries:1},{task_code:'review_tagging',data_class:'internal',version:2,enabled:false,timeout_seconds:'2.00',retries:0}]}));
  render(<AIGatewayWorkspace user={head} notify={vi.fn()}/>);
  await screen.findByRole('option',{name:'Отзывы'});
  expect(screen.getByLabelText('Ожидание одной попытки, секунды')).toHaveProperty('value','10.00');
  fireEvent.click(screen.getByRole('button',{name:'Проверить разрешение'}));
  fireEvent.change(screen.getByLabelText('Данные'),{target:{value:'internal'}});
  expect(screen.getByLabelText('Ожидание одной попытки, секунды')).toHaveProperty('value','2.00');
  await act(async()=>{pending.resolve({policy_allows_local_fixture:true});});
  expect(screen.queryByText('Локальный протокол разрешён настройками. Адаптер не вызывался.')).toBeNull();
 });
});
