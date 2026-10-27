import {useState} from 'react';
import {readdirSync} from 'node:fs';
import path from 'node:path';
import {describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,within} from '@testing-library/react';
import {getPageGuide,pageBreadcrumbs} from '../lib/pageGuides';
import {activeTab,Tabs} from '../ui/Tabs';
import {SearchInput} from '../ui/SearchInput';
import {PageTools,PageOptions} from '../ui/PageTools';

function pageFiles(dir:string):string[]{return readdirSync(dir,{withFileTypes:true}).flatMap(entry=>entry.isDirectory()?pageFiles(path.join(dir,entry.name)):entry.name==='page.tsx'?[path.join(dir,entry.name)]:[]);}
describe('page context and navigation',()=>{
 it('provides a specific guide for every workspace page, including object tabs',()=>{
  const root=path.resolve(process.cwd(),'app/(workspace)');
  const pages=pageFiles(root);expect(pages.length).toBeGreaterThan(50);
  for(const file of pages){const route='/'+path.relative(root,path.dirname(file)).replaceAll(path.sep,'/').replace(/\[[^\]]+\]/g,'object-example');const guide=getPageGuide(route);
   expect(guide.purpose,route).not.toBe('Информация и действия текущего раздела.');
   expect(guide.steps,route).toHaveLength(3);expect(guide.steps.every(step=>step.length>10),route).toBe(true);
  }
 });
 it('adds object context without using an opaque id as the visible label',()=>{
  expect(pageBreadcrumbs('/products/sku-private/economics',['tasks.read','catalog.read']).map(p=>p.label)).toEqual(['Главная','Товары','Карточка товара','Экономика товара']);
 });
 it('omits parent links that the current role cannot open',()=>{
  const crumbs=pageBreadcrumbs('/sales/prices/index',['sales.read']);
  expect(crumbs.filter(p=>p.href).map(p=>p.href)).toEqual(['/sales/prices']);
  expect(crumbs[0].href).toBeUndefined();
 });
 it('places the designer in the dedicated content block',()=>{
  expect(getPageGuide('/products/designer').root).toBe('/content');
  expect(pageBreadcrumbs('/products/designer',['design.read']).filter(p=>p.href).map(p=>p.href)).toEqual(['/content']);
 });
 it('chooses the closest tab for nested pages without matching unrelated prefixes',()=>{
  const items=[{href:'/finance',label:'Прибыль'},{href:'/finance/payouts',label:'Выплаты'},{href:'/finance/unit',label:'Экономика'}];
  expect(activeTab(items,'/finance/payouts/register')).toBe('/finance/payouts');
  expect(activeTab(items,'/finance/units')).toBe('/finance');
  render(<Tabs items={items} active="/finance/payouts/register"/>);
  expect(screen.getByRole('link',{name:'Выплаты'}).getAttribute('aria-current')).toBe('page');
  expect(screen.getByRole('link',{name:'Прибыль'}).getAttribute('aria-current')).toBeNull();
 });
 it('keeps breadcrumbs separate from page actions and provides a permitted back link',()=>{
  render(<PageTools path="/sales/prices/index" permissions={['sales.read']}/>);
  expect(screen.queryByText('Как работать')).toBeNull();expect(screen.queryByText('Вид')).toBeNull();
  expect(within(screen.getByRole('navigation',{name:'Назад к разделу'})).getByRole('link').getAttribute('href')).toBe('/sales/prices');
 });
 it('opens a light-dismiss popover from its button and closes it when navigating',()=>{
  // Outside clicks and Escape are the browser's own popover="auto" behaviour; jsdom has no Popover API.
  const props={permissions:['finance.read'],compact:false,onCompact:vi.fn()};
  const {container,rerender}=render(<PageOptions {...props} path="/finance"/>);
  const trigger=screen.getByRole('button',{name:'Меню страницы'}),panel=container.querySelector('[data-page-popover]') as HTMLElement;
  expect(panel.getAttribute('popover')).toBe('auto');expect(trigger.getAttribute('popovertarget')).toBe(panel.id);
  const hide=vi.fn();Object.assign(panel,{matches:(selector:string)=>selector===':popover-open'||Element.prototype.matches.call(panel,selector),hidePopover:hide});
  rerender(<PageOptions {...props} path="/finance/expenses"/>);expect(hide).toHaveBeenCalled();
 });
 it('shows instructions for the current page and permits changing only presentation',()=>{
  const change=vi.fn();render(<PageOptions path="/finance/expenses" compact={false} onCompact={change}/>);
  expect(screen.getByText(getPageGuide('/finance/expenses').steps[0],{exact:true})).toBeTruthy();
  const options=screen.getByRole('group',{name:'Плотность интерфейса',hidden:true});
  fireEvent.click(within(options).getByRole('button',{name:/Компактный/,hidden:true}));expect(change).toHaveBeenCalledWith(true);
 });
});
describe('clearable page searches',()=>{
 function Form({submit}:{submit:()=>void}){const [value,setValue]=useState('гранола');return <form onSubmit={event=>{event.preventDefault();submit();}}><SearchInput label="Поиск товара" name="q" value={value} onValueChange={setValue}/><button type="submit">Найти</button></form>;}
 it('clears the search, restores focus and never submits the surrounding form',()=>{
  const submit=vi.fn();render(<Form submit={submit}/>);
  fireEvent.click(screen.getByRole('button',{name:'Очистить поиск: Поиск товара'}));
  expect((screen.getByRole('textbox',{name:'Поиск товара'}) as HTMLInputElement).value).toBe('');
  expect(document.activeElement).toBe(screen.getByRole('textbox',{name:'Поиск товара'}));expect(submit).not.toHaveBeenCalled();
 });
 it('clears with Escape without triggering an outer Escape action',()=>{
  const outer=vi.fn();render(<div onKeyDown={outer}><Form submit={vi.fn()}/></div>);
  fireEvent.keyDown(screen.getByRole('textbox'),{key:'Escape'});
  expect((screen.getByRole('textbox') as HTMLInputElement).value).toBe('');expect(outer).not.toHaveBeenCalled();
 });
 it('respects a read-only search',()=>{
  const change=vi.fn();render(<SearchInput label="Источник" value="WB" onValueChange={change} readOnly/>);
  expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(true);fireEvent.keyDown(screen.getByRole('textbox'),{key:'Escape'});expect(change).not.toHaveBeenCalled();
 });
 it('calls an explicit filter-reset callback once when clearing',()=>{
  const change=vi.fn(),clear=vi.fn();render(<SearchInput label="Каталог" value="GR-001" onValueChange={change} onClear={clear}/>);
  fireEvent.click(screen.getByRole('button',{name:'Очистить поиск: Каталог'}));expect(change).toHaveBeenCalledWith('');expect(clear).toHaveBeenCalledTimes(1);
 });
 it('preserves an existing keyboard handler that claims Escape',()=>{
  const change=vi.fn(),clear=vi.fn();render(<SearchInput label="Каталог" value="GR-001" onValueChange={change} onClear={clear} onKeyDown={event=>event.preventDefault()}/>);
  fireEvent.keyDown(screen.getByRole('textbox'),{key:'Escape'});expect(change).not.toHaveBeenCalled();expect(clear).not.toHaveBeenCalled();
 });
});
