import {fireEvent,render,screen} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import {Package} from 'lucide-react';
import type {User} from '../lib/types';
import {WorkspaceSectionDirectory} from '../components/WorkspaceSectionDirectory';
import {WorkflowContext} from '../components/WorkflowContext';
import {WorkspaceNavigation,type WorkspacePage,workspaceGroups} from '../components/WorkspaceNavigation';
import {sectionScenarios} from '../lib/workspaceScenarios';
const user:User={roles:['head'],permissions:['catalog.read','design.read','finance.read','procurement.read'],role_names:{},demo:false};
const pages:WorkspacePage[]=[{id:'catalog',name:'Каталог',icon:Package,permission:'catalog.read'},{id:'designer',name:'Дизайнер',icon:Package,permission:'design.read'},{id:'procurement',name:'Заказы',icon:Package,permission:'procurement.read'},{id:'order-payments',name:'Оплаты',icon:Package,permission:'finance.read'},{id:'lot-costs',name:'Себестоимость',icon:Package,permission:'finance.read'}];
describe('scenario based section navigation',()=>{
 it('opens tools directly without selecting their process',()=>{
  const navigate=vi.fn();render(<WorkspaceSectionDirectory section="products" user={user} pages={pages} onNavigate={navigate}/>);
  fireEvent.click(screen.getByRole('button',{name:/^Дизайнер/}));expect(navigate).toHaveBeenCalledWith('designer',undefined);
 });
 it('searches secondary tools and keeps permission restrictions',()=>{
  const navigate=vi.fn();render(<WorkspaceSectionDirectory section="finance" user={{...user,permissions:['finance.read']}} pages={pages} onNavigate={navigate}/>);
  fireEvent.change(screen.getByRole('searchbox',{name:'Найти инструмент в разделе'}),{target:{value:'себестоимость'}});
  fireEvent.click(screen.getByRole('button',{name:/^Себестоимость/}));expect(navigate).toHaveBeenCalledWith('lot-costs',undefined);
  fireEvent.change(screen.getByRole('searchbox',{name:'Найти инструмент в разделе'}),{target:{value:'Каталог'}});
  expect(screen.getByRole('status').textContent).toContain('Инструменты не найдены');
 });
 it('keeps tools accessible when they have no registered scenario',()=>{
  const navigate=vi.fn();render(<WorkspaceSectionDirectory section="system" user={user} pages={[{id:'future-tool',name:'Новый инструмент',icon:Package}]} onNavigate={navigate}/>);
  fireEvent.click(screen.getByRole('button',{name:/^Новый инструмент/}));expect(navigate).toHaveBeenCalledWith('future-tool',undefined);
 });
 it('restores the selected process when returning from its tool',()=>{
  render(<WorkspaceSectionDirectory section="products" initialScenario="creative" user={user} pages={pages} onNavigate={()=>{}}/>);
  expect(screen.getByRole('button',{name:'Оформить товар'}).getAttribute('aria-pressed')).toBe('true');
  expect(screen.getByRole('button',{name:'Открыть: Дизайнер'})).toBeTruthy();
 });
 it('covers every business tool in the existing registry with a named process',()=>{
  for(const group of workspaceGroups.filter(item=>item.id!=='work'))for(const id of group.pages)expect(sectionScenarios[group.id].some(flow=>flow.steps.includes(id)),id).toBe(true);
 });
 it('opens a business directory instead of a default tool and removes duplicated sidebar tools',()=>{
  const open=vi.fn(),navigate=vi.fn();render(<WorkspaceNavigation user={user} section="products" current="overview" query="" onQueryChange={()=>{}} onNavigate={navigate} onOpenSection={open} pages={pages}/>);
  fireEvent.click(screen.getByRole('button',{name:'Товары'}));expect(open).toHaveBeenCalledWith('products');expect(navigate).not.toHaveBeenCalled();expect(screen.queryByRole('button',{name:'Каталог'})).toBeNull();
 });
 it('shows one process at a time and keeps its context when a tool is opened',()=>{
  const navigate=vi.fn();render(<WorkspaceSectionDirectory section="products" user={user} pages={pages} onNavigate={navigate}/>);
  expect(screen.queryByRole('button',{name:'Открыть: Дизайнер'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Оформить товар'}));fireEvent.click(screen.getByRole('button',{name:'Открыть: Дизайнер'}));expect(navigate).toHaveBeenCalledWith('designer','creative');
 });
 it('joins procurement and finance tools in one process without exposing forbidden tools',()=>{
  render(<WorkspaceSectionDirectory section="supply" user={{...user,permissions:['procurement.read']}} pages={pages} onNavigate={()=>{}}/>);
  expect(screen.getByRole('button',{name:'Открыть: Заказы'})).toBeTruthy();expect(screen.getByRole('button',{name:'Открыть: Оплаты'})).toBeTruthy();expect(screen.queryByRole('button',{name:'Открыть: Себестоимость'})).toBeNull();
 });
 it('rejects a stale directory click after permission revocation',()=>{
  const actor={...user,permissions:[...user.permissions]},navigate=vi.fn();render(<WorkspaceSectionDirectory section="products" user={actor} pages={pages} onNavigate={navigate}/>);
  const button=screen.getByRole('button',{name:'Открыть: Каталог'});actor.permissions=[];fireEvent.click(button);expect(navigate).not.toHaveBeenCalled();
 });
 it('keeps a cross-section process in compact context and rechecks rights on selection',()=>{
  const actor={...user,permissions:[...user.permissions]},navigate=vi.fn(),open=vi.fn();render(<WorkflowContext user={actor} current="lot-costs" pages={pages} onNavigate={navigate} scenarioKey="replenish" onOpenSection={open}/>);
  expect(screen.getByRole('button',{name:'Пополнить запас и принять поставку'})).toBeTruthy();const selector=screen.getByRole('combobox',{name:'Инструмент рабочего процесса'});fireEvent.change(selector,{target:{value:'procurement'}});expect(navigate).toHaveBeenCalledWith('procurement','replenish');actor.permissions=[];fireEvent.change(selector,{target:{value:'catalog'}});expect(navigate).toHaveBeenCalledTimes(1);
 });
});
