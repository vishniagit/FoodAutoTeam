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
 it('reveals the current catalog and page on a direct visit, while highlighting the parent',()=>{
  show();expect(screen.getByRole('button',{name:'Подменю: Продажи'}).getAttribute('aria-expanded')).toBe('true');
  expect(screen.getByRole('button',{name:'Аналитика'}).getAttribute('aria-expanded')).toBe('true');
  expect(screen.getByRole('link',{name:'Динамика продаж'}).getAttribute('aria-current')).toBe('page');expect(screen.getByRole('link',{name:'Продажи'}).getAttribute('aria-current')).toBe('location');
  expect(screen.getByRole('button',{name:'Цены и продвижение'})).toBeTruthy();expect(screen.queryByRole('link',{name:'Цены'})).toBeNull();
 });
 it('lets users explore another catalog without navigating, and calls onNavigate only for a real link',()=>{
  const navigate=vi.fn();show('/sales/trends',permissions,navigate);fireEvent.click(screen.getByRole('button',{name:'Подменю: Товары'}));
  expect(screen.getByRole('button',{name:'Каталог'}).getAttribute('aria-expanded')).toBe('true');expect(within(screen.getByRole('list',{name:'Товары: Каталог'})).getByRole('link',{name:'Товары'}).getAttribute('href')).toBe('/products');expect(navigate).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Характеристики'}));fireEvent.click(screen.getByRole('link',{name:'Пищевая информация'}));expect(navigate).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('button',{name:'Подменю: Продажи'}).getAttribute('aria-expanded')).toBe('false');
 });
 it('returns to the active branch after a route change, including Back',()=>{
  const tree=(path:string)=><WorkspaceSidebar key={path} path={path} permissions={permissions} entries={entries()}/>;const view=render(tree('/products'));
  fireEvent.click(screen.getByRole('button',{name:'Подменю: Товары'}));expect(screen.queryByRole('link',{name:'Товары',current:'page'})).toBeNull();view.rerender(tree('/sales/trends'));expect(screen.getByRole('link',{name:'Динамика продаж'}).getAttribute('aria-current')).toBe('page');view.rerender(tree('/products'));expect(screen.getByRole('link',{name:'Товары',current:'page'}).getAttribute('aria-current')).toBe('page');
 });
 it('derives product ownership from an entity URL and preserves the SKU and catalog filters',()=>{
  location.query='q=печенье&view=table';show('/products/sku-a/data');fireEvent.click(screen.getByRole('button',{name:'Характеристики'}));
  const link=new URL(screen.getByRole('link',{name:'Особенности товара'}).getAttribute('href')!,'https://test');expect(link.searchParams.get('sku')).toBe('sku-a');expect(new URLSearchParams(link.searchParams.get('catalog')!).get('q')).toBe('печенье');
 });
 it('uses the latest manually chosen product for every creative tool',()=>{
  location.query='designSku=sku-b';show('/products/editor');const pages=within(screen.getByRole('list',{name:'Новые продукты: Контент и дизайн'}));expect(pages.getByRole('link',{name:'Упаковка'}).getAttribute('href')).toContain('designSku=sku-b');expect(pages.getByRole('link',{name:'Изображения'}).getAttribute('aria-current')).toBe('page');
 });
 it('filters groups and leaves by their own permissions, including fallback workspace roots',()=>{
  const p=['reviews.read'];show('/sales/reviews',p);expect(screen.getByRole('link',{name:'Продажи'}).getAttribute('href')).toBe('/sales/reviews');expect(screen.queryByRole('button',{name:'Аналитика'})).toBeNull();expect(screen.getByRole('link',{name:'Шаблоны ответов'})).toBeTruthy();expect(screen.queryByRole('button',{name:'Подменю: Финансы'})).toBeNull();
 });
 it('uses the same hierarchy in the mobile dialog and closes after selecting a page',()=>{
  const close=vi.fn();render(<WorkspaceSidebar path="/finance/expenses" permissions={permissions} entries={entries()} appearance="dialog" onNavigate={close}/>);const button=screen.getByRole('button',{name:'Подменю: Финансы'});expect(button.getAttribute('aria-controls')).toBe('workspace-dialog-finance');expect(screen.getByRole('link',{name:'Себестоимость партий'}).getAttribute('href')).toBe('/finance/lot-costs');fireEvent.click(screen.getByRole('link',{name:'Себестоимость партий'}));expect(close).toHaveBeenCalledTimes(1);
 });
 it('retains task filters and leaves non-scoped destinations outside a product context',()=>{
  const params=new URLSearchParams('sku=sku-a&q=проверка&layout=list');expect(workspaceHref('/tasks?scope=mine','/tasks',params)).toContain('layout=list');expect(workspaceHref('/finance','/products/sku-a',params)).toBe('/finance');
 });
});
