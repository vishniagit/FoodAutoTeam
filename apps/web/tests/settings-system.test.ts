import {describe,expect,it} from 'vitest';
import {ago,verdict} from '../features/settings/System';
const worker=(status:string,age:number|null=10)=>({status,age_seconds:age,latest_error_code:status==='failed'?'DATABASE_ERROR':null,cycles:[]});
const outbox=(o:Partial<{pending:number;retry:number;dead:number}>={})=>({pending:0,retry:0,dead:0,oldest_age_seconds:null,by_type:{},dead_letters:[],dead_letters_truncated:false,...o});
describe('system state',()=>{
 it('says how long ago in words',()=>{
  expect(ago(null)).toBe('нет данных');expect(ago(12)).toBe('12 с назад');expect(ago(125)).toBe('2 мин назад');expect(ago(3*3600)).toBe('3 ч назад');expect(ago(5*86400)).toBe('5 дн назад');
 });
 it('puts the worst problem first',()=>{
  expect(verdict({worker:worker('succeeded'),outbox:outbox()})).toMatchObject({tone:'success',title:'Фоновая обработка работает'});
  expect(verdict({worker:worker('succeeded'),outbox:outbox({pending:3})}).text).toContain('в очереди 3');
  expect(verdict({worker:worker('succeeded'),outbox:outbox({retry:2})}).tone).toBe('warning');
  expect(verdict({worker:worker('succeeded'),outbox:outbox({retry:2,dead:1})}).title).toBe('Не удалось обработать событий: 1');
  expect(verdict({worker:worker('stale',600),outbox:outbox({dead:1})})).toMatchObject({tone:'error',title:'Фоновая обработка остановилась'});
  expect(verdict({worker:worker('stale',600),outbox:outbox()}).text).toContain('10 мин назад');
  expect(verdict({worker:worker('failed'),outbox:outbox()}).text).toContain('ошибка базы данных');
  expect(verdict({worker:worker('unknown',null),outbox:outbox()}).tone).toBe('warning');
 });
});
