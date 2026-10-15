import {describe,expect,it} from 'vitest';
import {grouped,who} from '../features/settings/Sessions';

describe('sessions',()=>{
 it('names a session by person or demo role',()=>{
  expect(who({kind:'oidc',subject:'anna',roles:['buyer']},{anna:'Анна Петрова'})).toBe('Анна Петрова');
  expect(who({kind:'oidc',subject:'bob',roles:['buyer']},{})).toBe('bob');
  expect(who({kind:'demo',subject:'demo:head',roles:['head']},{})).toBe('Руководитель (демо)');
 });
 it('groups by person with the current session first',()=>{
  const s=(id:string,subject:string,current:boolean,exp:string)=>({id,kind:'oidc' as const,subject,roles:['buyer'],expires_at:exp,is_current:current});
  const g=grouped([s('1','a',false,'2026-10-02'),s('2','b',false,'2026-10-01'),s('3','a',true,'2026-10-03')],{a:'Анна',b:'Борис'});
  expect(g.map(([n,l])=>[n,l.map(x=>x.id)])).toEqual([['Анна',['3','1']],['Борис',['2']]]);
 });
});
