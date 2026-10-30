import {fireEvent,render,screen,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {WorkspaceSidebar} from '../features/workspace/WorkspaceSidebar';
import {routes,workspaceSections} from '../lib/nav';
import {workspaceHref} from '../lib/workspaceHref';
const location=vi.hoisted(()=>({query:''}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(location.query)}));
const permissions=[...new Set(routes.flatMap(route=>route.permission?[route.permission]:[]))];
const entries=(p=permissions)=>workspaceSections(p).filter(entry=>entry.label!=='Настройки');
function show(path='/sales/trends',p=permissions,onNavigate=vi.fn()){return render(<WorkspaceSidebar key={path} path={path} permissions={p} entries={entries(p)} onNavigate={onNavigate}/>)}
beforeEach(()=>{location.query=''});
describe('workspace sidebar hierarchy',()=>{
 it('reveals every group in one section and highlights only the current page',()=>{
  show();expect(screen.getByRole('button',{name:'Подменю: Продажи'}).getAttribute('aria-expanded')).toBe('true');
  expect(screen.getByText('Аналитика').tagName).toBe('P');
  expect(screen.getByRole('link',{name:'Динамика продаж'}).getAttribute('aria-current')).toBe('page');expect(document.querySelectorAll('[aria-current]')).toHaveLength(1);
  expect(screen.getByText('Цены и реклама').tagName).toBe('P');expect(screen.getByRole('link',{name:'Цены'})).toBeTruthy();
 });
 it('lets users explore another catalog without navigating, and calls onNavigate only for a real link',()=>{
  const navigate=vi.fn();show('/sales/trends',permissions,navigate);fireEvent.click(screen.getByRole('button',{name:'Подменю: Товары'}));
  expect(screen.getByText('Каталог').tagName).toBe('P');expect(within(screen.getByRole('list',{name:'Товары: Каталог'})).getByRole('link',{name:'Товары'}).getAttribute('href')).toBe('/products');expect(navigate).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('link',{name:'Пищевая информация'}));expect(navigate).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('button',{name:'Подменю: Продажи'}).getAttribute('aria-expanded')).toBe('false');
 });
 it('returns to the active branch after a route change, including Back',()=>{
  const tree=(path:string)=><WorkspaceSidebar key={path} path={path} permissions={permissions} entries={entries()}/>;const view=render(tree('/products'));
  fireEvent.click(screen.getByRole('button',{name:'Подменю: Товары'}));expect(screen.queryByRole('link',{name:'Товары',current:'page'})).toBeNull();view.rerender(tree('/sales/trends'));expect(screen.getByRole('link',{name:'Динамика продаж'}).getAttribute('aria-current')).toBe('page');view.rerender(tree('/products'));expect(screen.getByRole('link',{name:'Товары',current:'page'}).getAttribute('aria-current')).toBe('page');
 });
 it('derives product ownership from an entity URL and preserves the SKU and catalog filters',()=>{
  location.query='q=печенье&view=table';show('/products/sku-a/data');
  const link=new URL(screen.getByRole('link',{name:'Особенности товара'}).getAttribute('href')!,'https://test');expect(link.searchParams.get('sku')).toBe('sku-a');expect(new URLSearchParams(link.searchParams.get('catalog')!).get('q')).toBe('печенье');
 });
 it('uses the latest manually chosen product for every creative tool',()=>{
  location.query='designSku=sku-b';show('/products/editor');const pages=within(screen.getByRole('list',{name:'Контент и дизайн: Контент и дизайн'}));expect(pages.getByRole('link',{name:'Упаковка'}).getAttribute('href')).toContain('designSku=sku-b');expect(pages.getByRole('link',{name:'Изображения'}).getAttribute('aria-current')).toBe('page');
 });
 it('filters groups and leaves by their own permissions, including fallback workspace roots',()=>{
  const p=['reviews.read'];show('/sales/reviews',p);expect(screen.getByRole('button',{name:'Подменю: Продажи'})).toBeTruthy();expect(screen.queryByText('Аналитика')).toBeNull();expect(screen.getByRole('link',{name:'Отзывы и вопросы'})).toBeTruthy();expect(screen.queryByRole('link',{name:'Шаблоны ответов'})).toBeNull();expect(screen.queryByRole('button',{name:'Подменю: Финансы'})).toBeNull();
 });
 it('uses the same hierarchy in the mobile dialog and closes after selecting a page',()=>{
  const close=vi.fn();render(<WorkspaceSidebar path="/finance/expenses" permissions={permissions} entries={entries()} appearance="dialog" onNavigate={close}/>);const button=screen.getByRole('button',{name:'Подменю: Финансы'});expect(button.getAttribute('aria-controls')).toBe('workspace-dialog-finance');expect(screen.getByRole('link',{name:'Себестоимость партий'}).getAttribute('href')).toBe('/finance/lot-costs');fireEvent.click(screen.getByRole('link',{name:'Себестоимость партий'}));expect(close).toHaveBeenCalledTimes(1);
 });
 it('leaves personal tasks and calendar to the pinned navigation',()=>{
  show('/tasks');expect(screen.queryByRole('link',{name:'Мои задачи'})).toBeNull();expect(screen.queryByRole('link',{name:'Календарь'})).toBeNull();expect(screen.getByRole('link',{name:'Задачи команды'})).toBeTruthy();
 });
 it('retains task filters and leaves non-scoped destinations outside a product context',()=>{
  const params=new URLSearchParams('sku=sku-a&q=проверка&layout=list');expect(workspaceHref('/tasks?scope=mine','/tasks',params)).toContain('layout=list');expect(workspaceHref('/finance','/products/sku-a',params)).toBe('/finance');
 });
});

it.each(['/settings','/tools/effort','/settings/tools'])('collapses the Settings tools into one catalog link at %s',path=>{
 render(<WorkspaceSidebar path={path} permissions={permissions} roles={['admin']} entries={workspaceSections(permissions,['admin'])}/>);
 const settings=within(screen.getByRole('list',{name:'Подменю: Настройки'})),links=settings.getAllByRole('link');
 expect(links.length).toBeLessThanOrEqual(13);expect(links.filter(link=>link.getAttribute('href')==='/settings/modules')).toHaveLength(1);expect(links.filter(link=>link.getAttribute('href')==='/settings/tools')).toHaveLength(1);expect(settings.queryByRole('link',{name:'Усилия команды'})).toBeNull();
 if(path!=='/settings')expect(settings.getByRole('link',{name:'Служебные инструменты'}).getAttribute('aria-current')).toBe('page');
});

describe('sidebar clusters and icons',()=>{
 const clusters=()=>[...document.querySelectorAll('[data-ui=workspace-sidebar] > div > p')].map(p=>p.textContent);
 it('groups sections under clusters in registry order and drops an empty cluster',()=>{
  const view=render(<WorkspaceSidebar path="/sales/trends" permissions={permissions} roles={['admin']} entries={workspaceSections(permissions,['admin'])}/>);
  expect(clusters()).toEqual(['Работа','Продажи и деньги','Управление']);view.unmount();
  show('/sales/reviews',['reviews.read']);expect(clusters()).toEqual(['Продажи и деньги']);
 });
 it('gives every child page an icon that no sibling page shares',()=>{
  render(<WorkspaceSidebar path="/" permissions={permissions} roles={['admin']} entries={workspaceSections(permissions,['admin'])}/>);
  for(const button of screen.getAllByRole('button',{name:/^Подменю: /})){
   fireEvent.click(button);const links=within(screen.getByRole('list',{name:button.getAttribute('aria-label')!})).getAllByRole('link');
   const icons=links.map(link=>link.querySelector('svg')?.getAttribute('class'));expect(icons.every(Boolean)).toBe(true);expect(new Set(icons).size).toBe(icons.length);
  }
 });
 it('keeps names in tooltips in the collapsed rail',()=>{
  render(<WorkspaceSidebar path="/finance/pnl" permissions={permissions} entries={entries()} rail/>);
  const finance=screen.getByRole('link',{name:'Финансы'});expect(finance.getAttribute('title')).toBe('Финансы');expect(finance.getAttribute('aria-current')).toBe('page');expect(finance.textContent).toBe('');expect(screen.queryByRole('button',{name:/^Подменю/})).toBeNull();
 });
});
