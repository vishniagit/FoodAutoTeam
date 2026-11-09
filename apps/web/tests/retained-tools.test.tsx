import {fireEvent,render,screen} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import {retainedTools,retainedAllowed,toolByPath,toolTarget} from '../lib/retainedTools';
import {workspaceNavigation} from '../lib/workspaceNavigation';
import {getPageGuide} from '../lib/pageGuides';
import {ToolDirectory} from '../features/workspace/ToolDirectory';
import {RetainedTool} from '../features/workspace/RetainedTool';
import Legacy from '../app/legacy/[[...screen]]/page';
import ToolPage from '../app/(workspace)/tools/[tool]/page';
const state=vi.hoisted(()=>({permissions:['tasks.read','catalog.read','catalog.write','quality.read'],roles:['head']}));
vi.mock('next/navigation',()=>({useRouter:()=>({push:vi.fn()}),redirect:(href:string)=>{throw new Error('REDIRECT '+href)},notFound:()=>{throw new Error('NOT_FOUND')}}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({...state,role_names:{},demo:false})}));
vi.mock('next/dynamic',()=>({default:()=>()=> <p>Сохранённый инструмент</p>}));
const user={roles:['head'],permissions:['tasks.read','catalog.read','catalog.write','quality.read','notifications.read','suppliers.read','procurement.read','crm.read','content.read','ideas.read','finance.read','sales.read','marketplace_reports.read','audit.read','team.read','team.write','design.read','integrations.read','automation.write','reviews.read','samples.read','compliance.read','approvals.read'],role_names:{},demo:false};
describe('retained tool entry points',()=>{
 it.each(retainedTools.filter(tool=>!tool.retained))('redirects the historical /tools/$id address to its current section',async tool=>{
  await expect(ToolPage({params:Promise.resolve({tool:tool.id}),searchParams:Promise.resolve({})})).rejects.toThrow('REDIRECT '+tool.href);
 });
 it('keeps real tools in place and preserves safe context without overriding a fixed destination',async()=>{
  const page=await ToolPage({params:Promise.resolve({tool:'price-economics'}),searchParams:Promise.resolve({})});
  expect(page.props.id).toBe('price-economics');
  await expect(ToolPage({params:Promise.resolve({tool:'tasks'}),searchParams:Promise.resolve({scope:'mine',q:'кофе',redirect:'https://untrusted.test'})})).rejects.toThrow('REDIRECT /tasks?q=%D0%BA%D0%BE%D1%84%D0%B5&scope=mine');
  await expect(ToolPage({params:Promise.resolve({tool:'notifications'}),searchParams:Promise.resolve({notifications:'closed'})})).rejects.toThrow('REDIRECT /settings/notifications?notifications=open');
  await expect(ToolPage({params:Promise.resolve({tool:'unknown'}),searchParams:Promise.resolve({})})).rejects.toThrow('NOT_FOUND');
 });
 it('assigns every one of 86 original tools a unique, navigable entry without legacy URLs',()=>{
  expect(retainedTools).toHaveLength(86);expect(new Set(retainedTools.map(t=>t.id)).size).toBe(86);
  for(const tool of retainedTools){expect(tool.href.startsWith('/legacy/')).toBe(false);expect(toolTarget(tool.id)).toBe(tool.href);if(tool.retained){expect(toolByPath(tool.href)?.id).toBe(tool.id);expect(getPageGuide(tool.href).title).toBe(tool.label);const nav=workspaceNavigation(tool.href,user.permissions);expect(nav?.id).toBe('settings');expect(nav?.active).toBe(tool.href);expect(nav?.group.items.some(i=>i.href===tool.href)).toBe(retainedAllowed(tool,user))}}
 });
 it('keeps primary task navigation compact and gives retained tools their own active submenu',()=>{
  expect(workspaceNavigation('/tasks',user.permissions)?.groups).toHaveLength(3);const nav=workspaceNavigation('/tools/task-transitions',user.permissions);expect(nav?.group.id).toBe('tools');expect(nav?.group.label).toBe('Служебные инструменты');
 });
 it('preserves exceptional permission combinations and administrator policy',()=>{
  const test=(id:string,permissions:string[],roles=['buyer'])=>retainedAllowed(retainedTools.find(t=>t.id===id)!,{roles,permissions});
  expect(test('access-policies',['team.write'])).toBe(false);expect(test('access-policies',['team.write'],['admin'])).toBe(true);expect(test('pii-lifecycle',['crm.read'])).toBe(true);expect(test('order-payments',['finance.read'])).toBe(true);expect(toolTarget('order-payments')).toBe('/tools/order-payments');expect(toolTarget('supplier-sku-conditions')).toBe('/tools/supplier-sku-conditions');expect(toolTarget('sales')).toBe('/tools/sales');expect(test('supplier-sku-conditions',['catalog.read'])).toBe(false);expect(test('supplier-sku-conditions',['catalog.read','procurement.read'])).toBe(true);
 });
 it('searches inline tools by module and name, with a compact initial list',()=>{
  const {rerender}=render(<ToolDirectory user={user}/>);expect(screen.getAllByRole('link').length).toBeLessThanOrEqual(6);
  fireEvent.click(screen.getByRole('button',{name:/Все инструменты/}));expect(screen.getAllByRole('link').length).toBeGreaterThan(30);
  rerender(<ToolDirectory user={user} query="товары источники"/>);expect(screen.getByRole('link',{name:/Источники полей карточки/}).getAttribute('href')).toBe('/tools/core-field-provenance');
  rerender(<ToolDirectory user={user} query="Ничеготакогонет"/>);expect(screen.queryByRole('link')).toBeNull();
 });
 it('does not show role-inaccessible tools and closes search on navigation',()=>{
  const close=vi.fn();render(<ToolDirectory user={{...user,permissions:['tasks.read']}} onNavigate={close}/>);expect(screen.queryByRole('link',{name:/Бюджеты AI/})).toBeNull();fireEvent.click(screen.getByRole('link',{name:/История переходов задач/}));expect(close).toHaveBeenCalledOnce();
 });
 it('denies a tool before loading its original implementation',()=>{
  render(<RetainedTool id="finance-mapping"/>);expect(screen.getByRole('heading',{name:'Недостаточно прав доступа'})).toBeTruthy();expect(screen.queryByText('Сохранённый инструмент')).toBeNull();
 });
 it('renders a retained module with a single current title inside the common shell',()=>{
  render(<RetainedTool id="import-defects"/>);expect(screen.getByRole('heading',{level:1}).textContent).toBe('Дефекты импорта');expect(screen.getByText('Сохранённый инструмент')).toBeTruthy();
 });
 it('redirects old URLs to the modern entry while keeping only supported context parameters',async()=>{
  await expect(Legacy({params:Promise.resolve({screen:['core-field-provenance']}),searchParams:Promise.resolve({sku:'sku-17',catalog:'q=granola',redirect:'https://untrusted.test'})})).rejects.toThrow('REDIRECT /tools/core-field-provenance?sku=sku-17&catalog=q%3Dgranola');
  await expect(Legacy({params:Promise.resolve({screen:['tasks']}),searchParams:Promise.resolve({})})).rejects.toThrow('REDIRECT /tasks');
  await expect(Legacy({params:Promise.resolve({screen:['unknown']}),searchParams:Promise.resolve({})})).rejects.toThrow('NOT_FOUND');
 });
});
