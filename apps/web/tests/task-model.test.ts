import {describe,expect,it} from 'vitest';
import {compareTasks,due,tone,type Item} from '../features/tasks/taskModel';
import {compareDeadlines,isTaskOverdue,taskDeadline} from '../lib/taskDeadline';
import {timestamp} from '../lib/format';
import {date} from '../lib/types';

const task:Item={id:'dated',title:'Проверить поставку',status:'open',status_name:'Открыта',priority:'normal',role:'buyer',role_name:'Закупщик',source:'manual',source_name:'Вручную',automatic:false,due_at:'2026-10-18T12:00:00Z',created_at:'2026-10-10T09:00:00Z',bucket:'later',overdue_days:0,product:null,href:null,link_label:null,assignee_name:null,version:1,can_update:true,next:'in_progress'};
describe('task deadlines',()=>{
 it('labels a missing deadline and never treats it as overdue, even with a stale bucket',()=>{
  const undated={...task,due_at:null,bucket:'overdue' as const,overdue_days:10};
  expect(taskDeadline(null)).toBe('Без срока');expect(taskDeadline(null,date)).toBe('Без срока');
  expect(isTaskOverdue(null,Date.parse('2099-01-01'))).toBe(false);
  expect(due(undated)).toBe('Без срока');expect(tone(undated)).toBe('neutral');
 });
 it('keeps dated formatting, overdue boundaries and closure history',()=>{
  expect(taskDeadline(task.due_at)).toBe(timestamp(task.due_at));
  expect(taskDeadline(task.due_at,date)).toBe(date(task.due_at!));
  const instant=Date.parse(task.due_at!);
  expect(isTaskOverdue(task.due_at,instant)).toBe(false);expect(isTaskOverdue(task.due_at,instant+1)).toBe(true);
  expect(due(task)).toBe('срок '+timestamp(task.due_at));
  expect(due({...task,bucket:'overdue',overdue_days:2})).toBe('просрочена на 2 дн.');
  expect(tone({...task,bucket:'overdue'})).toBe('error');
  expect(due({...task,due_at:null,status:'done',closed_at:'2026-10-20T12:00:00Z',closed_how:'выполнена'})).toBe('закрыта '+timestamp('2026-10-20T12:00:00Z')+' · выполнена');
 });
 it('sorts nulls last with a stable tie for two missing deadlines',()=>{
  expect(compareDeadlines(null,null)).toBe(0);expect(compareDeadlines(null,task.due_at)).toBe(1);expect(compareDeadlines(task.due_at,null)).toBe(-1);
  expect([null,'2026-10-20T00:00:00Z',null,'2026-10-18T00:00:00Z'].sort(compareDeadlines)).toEqual(['2026-10-18T00:00:00Z','2026-10-20T00:00:00Z',null,null]);
 });
 it.each(['due','priority','newest'])('puts undated tasks last for %s sorting and preserves the dated ordering',sort=>{
  const older={...task,id:'older'},newer={...task,id:'newer',priority:'high',due_at:'2026-10-19T12:00:00Z',created_at:'2026-10-11T09:00:00Z'};
  const undated={...newer,id:'undated',due_at:null,created_at:'2026-10-30T09:00:00Z'};
  const sorted=[undated,newer,older].sort((a,b)=>compareTasks(a,b,sort));
  expect(sorted.map(row=>row.id)).toEqual(sort==='due'?['older','newer','undated']:['newer','older','undated']);
 });
});
