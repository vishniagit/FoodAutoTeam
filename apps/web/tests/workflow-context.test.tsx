import {fireEvent,render,screen} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import {Package} from 'lucide-react';
import {WorkflowContext} from '../components/WorkflowContext';
import type {User} from '../lib/types';

const user:User={roles:['head'],permissions:['crm.read','reviews.read'],role_names:{},demo:true};
const pages=[{id:'crm',name:'CRM',icon:Package,permission:'crm.read'},{id:'reviews',name:'Покупатели',icon:Package,permission:'reviews.read'},{id:'review-analysis',name:'Темы отзывов',icon:Package,permission:'reviews.read'}];
describe('related workflow navigation',()=>{
 it('groups additional tools by their business purpose and navigates from the selector',()=>{
  const navigate=vi.fn();const productUser={...user,permissions:['catalog.read','quality.read']};
  render(<WorkflowContext user={productUser} current="catalog" pages={[{id:'catalog',name:'Каталог',icon:Package,permission:'catalog.read'},{id:'food-specs',name:'Характеристики товара',icon:Package,permission:'catalog.read'},{id:'catalog-quality',name:'История качества',icon:Package,permission:'quality.read'}]} onNavigate={navigate}/>);
  const tools=screen.getByRole('combobox',{name:'Другие инструменты раздела'});
  expect(tools.querySelector('optgroup[label="Данные товара"]')?.textContent).toContain('Характеристики товара');
  expect(tools.querySelector('optgroup[label="Документы и контроль качества"]')?.textContent).toContain('История качества');
  fireEvent.change(tools,{target:{value:'food-specs'}});expect(navigate).toHaveBeenCalledWith('food-specs');
 });
 it('links existing screens without mounting their workspaces',()=>{
  const navigate=vi.fn();render(<WorkflowContext user={user} current="reviews" pages={pages} onNavigate={navigate}/>);
  expect(screen.getByRole('button',{name:'Перейти: Покупатели'}).getAttribute('aria-current')).toBe('page');
  fireEvent.click(screen.getByRole('button',{name:'Перейти: Темы отзывов'}));expect(navigate).toHaveBeenCalledWith('review-analysis');
 });
 it('does not expose related screens outside the current role',()=>{
  render(<WorkflowContext user={{...user,permissions:['crm.read']}} current="crm" pages={pages} onNavigate={vi.fn()}/>);
  expect(screen.queryByRole('navigation')).toBeNull();
 });
 it('has no unrelated process on the overview',()=>{
  render(<WorkflowContext user={user} current="overview" pages={pages} onNavigate={vi.fn()}/>);
  expect(screen.queryByRole('navigation')).toBeNull();
 });
 it('rechecks a revoked permission when a previously rendered button is clicked',()=>{
  const currentUser={...user,permissions:[...user.permissions]},navigate=vi.fn();
  render(<WorkflowContext user={currentUser} current="reviews" pages={pages} onNavigate={navigate}/>);
  currentUser.permissions.splice(0,currentUser.permissions.length,'crm.read');
  fireEvent.click(screen.getByRole('button',{name:'Перейти: Темы отзывов'}));expect(navigate).not.toHaveBeenCalled();
 });
});
