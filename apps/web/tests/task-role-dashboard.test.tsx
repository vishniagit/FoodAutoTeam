import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {RoleDashboardWorkspace} from '../components/RoleDashboardWorkspace';
vi.mock('../lib/api',()=>({api:vi.fn()}));
it('shows undated actions last and excludes them from overdue actions',async()=>{
 const action={id:'dated',title:'Проверить поставку',role:'buyer',status:'open',due_at:'2026-10-07T10:00:00Z',overdue:true};
 vi.mocked(api).mockResolvedValue({cards:[],actions:[{...action,id:'none',title:'План без даты',due_at:null},action],actions_total:2,as_of:'2026-10-06T10:00:00Z',period_start:'2026-09-30T10:00:00Z',limitations:{}});
 render(<RoleDashboardWorkspace user={{roles:['head'],permissions:['tasks.read'],role_names:{},demo:false}} onNavigate={vi.fn()}/>);
 await screen.findByText('Без срока');
 expect(screen.getAllByRole('row').slice(1).map(row=>row.textContent)).toEqual([expect.stringContaining('Проверить поставку'),expect.stringContaining('План без даты')]);
 fireEvent.click(screen.getByRole('button',{name:'Просроченные'}));
 expect(screen.queryByRole('button',{name:'План без даты'})).toBeNull();
 expect(screen.getByRole('button',{name:'Проверить поставку'})).toBeTruthy();
});
