import {act,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {NotificationCenter} from '../components/NotificationCenter';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const user:User={roles:['buyer'],permissions:['notifications.read'],role_names:{},demo:false};
const notice={id:'n1',title:'Новое сообщение по задаче',kind:'task.discussion',object_ref:'t1',role:'buyer',event_count:1,read_at:null,resolved_at:null,created_at:'2026-10-10T12:00:00Z'};
beforeEach(()=>{vi.useFakeTimers();vi.mocked(api).mockReset();});
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();});
describe('notification center',()=>{
 it('does not replay old notices as pushes, then opens a new exact task',async()=>{
  const open=vi.fn();vi.mocked(api).mockResolvedValue({items:[notice],has_more:false,next_cursor:null});
  render(<NotificationCenter user={user} onOpenWork={open}/>);await act(async()=>{});
  expect(screen.queryByText(notice.title)).toBeNull();expect(screen.getByRole('button',{name:'Уведомления · 1'})).toBeTruthy();
  vi.mocked(api).mockResolvedValue({items:[{...notice,event_count:2}],has_more:false,next_cursor:null});await act(async()=>{await vi.advanceTimersByTimeAsync(15000);});
  expect(screen.getByText(notice.title)).toBeTruthy();fireEvent.click(screen.getByRole('button',{name:'Открыть командную работу'}));expect(open).toHaveBeenCalledWith({kind:'task',id:'t1'});
 });
 it('shows history under the bell and preserves role read semantics',async()=>{
  vi.mocked(api).mockResolvedValue({items:[notice],has_more:false,next_cursor:null});render(<NotificationCenter user={user} onOpenWork={()=>{}}/>);await act(async()=>{});
  fireEvent.click(screen.getByRole('button',{name:'Уведомления · 1'}));expect(screen.getByRole('dialog',{name:'Центр уведомлений'})).toBeTruthy();
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Прочитано'}));});
  expect(vi.mocked(api).mock.calls).toContainEqual(['/notifications/n1/read','POST']);expect(screen.getByText('Новых уведомлений нет.')).toBeTruthy();
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'История'}));});expect(screen.getByText(notice.title)).toBeTruthy();
 });
 it('does not poll or expose a bell without notification read access',async()=>{
  render(<NotificationCenter user={{...user,permissions:[]}} onOpenWork={()=>{}}/>);await act(async()=>{await vi.advanceTimersByTimeAsync(15000);});expect(vi.mocked(api)).not.toHaveBeenCalled();expect(screen.queryByRole('button')).toBeNull();
 });
});
