import {fireEvent,render,screen,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {CRMWorkspace} from '../components/CRMWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const mocked=vi.mocked(api);
const user:User={roles:['head'],permissions:['crm.read'],role_names:{},demo:false};
const summary={total:8,open_amount:'9999999999999999.99',won_amount:'20.01',stages:[{stage:'new',count:4},{stage:'won',count:2},{stage:'lost',count:1}],unknown_stage_count:1,as_of:'2026-10-06T00:00:00Z',scope:'tenant_all_deals'};
function mount(data=summary){mocked.mockImplementation(async path=>path==='/crm/deals-report'?data:{items:[],next_cursor:null,has_more:false,as_of:data.as_of});render(<CRMWorkspace user={user} notify={vi.fn()} onChange={vi.fn(async()=>{})}/>);}
beforeEach(()=>mocked.mockReset());
describe('Визуальная сводка CRM',()=>{
 it('полосы используют общий итог, а выигранные и закрытые без сделки не смешиваются',async()=>{
  mount();fireEvent.click(screen.getByText('Сводка CRM'));const bar=await screen.findByRole('img',{name:'Новые: 4 из 8 сделок'});
  expect(bar.querySelectorAll('rect')[1].getAttribute('width')).toBe('150');
  expect(screen.getByRole('img',{name:'Выиграны: 2 из 8 сделок'})).toBeTruthy();
  expect(screen.getByRole('img',{name:'Закрыты без сделки: 1 из 8 сделок'})).toBeTruthy();
  expect(screen.getByText('Неизвестные стадии: 1')).toBeTruthy();
  expect(screen.getByText('Текущие количества · не конверсия')).toBeTruthy();
  expect((await screen.findByText('9 999 999 999 999 999,99 ₽')).textContent).toBe('9\u00a0999\u00a0999\u00a0999\u00a0999\u00a0999,99\u00a0₽');
  expect(mocked.mock.calls).toHaveLength(2);expect(mocked.mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
 });
 it('несогласованные данные показывают исходные числа без выдуманной диаграммы',async()=>{
  mount({...summary,total:2});fireEvent.click(screen.getByText('Сводка CRM'));
  expect(await screen.findByText('Счётчики стадий не позволяют построить согласованное распределение.')).toBeTruthy();
  expect(screen.queryByRole('img')).toBeNull();expect(screen.getByText('Новые: 4')).toBeTruthy();
 });
 it('подтверждённый пустой источник отображается без фальшивой конверсии',async()=>{
  mount({...summary,total:0,open_amount:'0',won_amount:'0',stages:[],unknown_stage_count:0});fireEvent.click(screen.getByText('Сводка CRM'));
  expect(await screen.findByText('Зарегистрированных сделок пока нет.')).toBeTruthy();
  expect(screen.queryByRole('img')).toBeNull();
 });
 it('сделки показаны таблицей с атрибутами; аналитика скрыта до явного открытия',async()=>{
  const row={id:'d1',title:'Поставка для клиента',customer_id:'c1',customer_name:'ООО Клиент',customer_active:true,amount:'2500.01',owner_role:'product_manager',assignee_id:null,assignee_name:null,expected_on:'2026-10-12',stage:'new',version:4,can_update:true,parent_links_complete:true};
  mocked.mockImplementation(async path=>path==='/crm/deals-report'?summary:{items:[row],next_cursor:null,has_more:false,as_of:summary.as_of});
  render(<CRMWorkspace user={user} notify={vi.fn()} onChange={vi.fn(async()=>{})}/>);
  const table=await screen.findByRole('table',{name:'Сделки CRM'});
  expect(within(table).getAllByRole('columnheader').map(node=>node.textContent)).toEqual(['Сделка','Клиент','Стадия','Сумма','Ответственный','Плановая дата','Действия']);
  expect(within(table).getByText('ООО Клиент')).toBeTruthy();
  expect(within(table).getByText('2 500,01 ₽')).toBeTruthy();
  expect(within(table).getByRole('button',{name:'История сделки: Поставка для клиента'})).toBeTruthy();
  expect(screen.getByText('Сводка CRM').closest('details')).toHaveProperty('open',false);
  expect(within(table).getByRole('button',{name:'Действия сделки: Поставка для клиента'})).toHaveProperty('ariaExpanded','false');
  expect(within(table).queryByRole('button',{name:'История'})).toBeNull();
  expect(mocked.mock.calls).toHaveLength(2);
 });

 it('действие создания следует вкладке, сводка находится после рабочего списка',async()=>{
  mount();const table=await screen.findByRole('table',{name:'Сделки CRM'});
  expect(screen.getByRole('button',{name:'Новая сделка'})).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Новый клиент'})).toBeNull();
  expect(table.compareDocumentPosition(screen.getByText('Сводка CRM')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Клиенты'}));
  expect(screen.getByRole('button',{name:'Новый клиент'})).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Новая сделка'})).toBeNull();
 });

});
