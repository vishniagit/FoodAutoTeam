import {describe,expect,it} from 'vitest';
import {dueText,hintText,hoursText,type RuleRow} from '../features/team/TaskRules';

const row=(x:Partial<RuleRow>):RuleRow=>({code:'S9',name:'Ошибка в карточке товара',role:'product_manager',role_name:'Продакт',mode:'active',priority:'normal',days:5,source:'v2.s9',last_run_at:null,signals:12,held:0,owners:1,
 median_hours:null,hints:['stuck'],open:12,overdue:12,high:0,unassigned:12,created:12,closed:0,by_rule:0,by_people:0,within_day:0,mass:0,...x});

describe('task rules',()=>{
 it('says the priority, deadline and time to close',()=>{
  expect(dueText(row({}))).toBe('Обычный · 5 рабочих дней');expect(dueText(row({priority:'high',days:1}))).toBe('Высокий · 1 рабочий день');
  expect(dueText(row({days:2}))).toBe('Обычный · 2 рабочих дня');
  expect([hoursText(null),hoursText(0.2),hoursText(12.1),hoursText(72.8)]).toEqual(['—','меньше часа','12 ч','3 дн.']);
 });
 it('says what to fix',()=>{
  expect(hintText(row({}),'stuck')).toBe('12 из 12 открытых просрочены, без исполнителя — 12. Назначьте ответственного или поменяйте срок под эту работу');
  expect(hintText(row({closed:100,within_day:99}),'jumpy')).toMatch(/^99 из 100 закрытых за 30 дней закрылись сами в первые сутки/);
  expect(hintText(row({}),'off')).toContain('ждёт, пока его включат');
  expect(hintText(row({}),'stuck',true)).toBe('12 из 12 открытых просрочены');
  expect(hintText(row({owners:0}),'stuck')).toBe('12 из 12 открытых просрочены. Сотрудников с ролью «Продакт» нет — задачи некому назначить');
 });
});
