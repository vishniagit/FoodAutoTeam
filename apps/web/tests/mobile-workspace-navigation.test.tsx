import {fireEvent,render,screen} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import {MobileWorkspaceNavigation} from '../components/MobileWorkspaceNavigation';
const user={roles:['head'],permissions:['tasks.read'],role_names:{},demo:false};
describe('Mobile primary navigation',()=>{
 it('opens actual work and section navigation and marks the current context',()=>{
 const go=vi.fn(),menu=vi.fn();render(<MobileWorkspaceNavigation user={user} current="tasks" section={null} menuOpen={false} onNavigate={go} onMenu={menu}/>);
 const work=screen.getByRole('button',{name:'Мобильная навигация: командная работа'});expect(work.getAttribute('aria-current')).toBe('page');fireEvent.click(work);expect(go).toHaveBeenCalledWith('tasks');fireEvent.click(screen.getByRole('button',{name:'Мобильная навигация: разделы'}));expect(menu).toHaveBeenCalledOnce();
 });
 it('omits team work when the user cannot read tasks or approvals',()=>{
 render(<MobileWorkspaceNavigation user={{...user,permissions:[]}} current="overview" section={null} menuOpen={false} onNavigate={vi.fn()} onMenu={vi.fn()}/>);expect(screen.queryByRole('button',{name:'Мобильная навигация: командная работа'})).toBeNull();
 });
});
