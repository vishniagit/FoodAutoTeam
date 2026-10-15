import {describe,expect,it} from 'vitest';
import {matches,released} from '../features/team/People';

describe('team people',()=>{
 const p={open:5,active:true,subject:'anna',open_by_role:{buyer:3,logistician:2}};
 it('counts tasks that go back to the role queue',()=>{
  expect(released(p,{name:'Анна',roles:['buyer','logistician'],subject:'anna',active:true})).toBe(0);
  expect(released(p,{name:'Анна',roles:['buyer'],subject:'anna',active:true})).toBe(2);
  expect(released(p,{name:'Анна',roles:['buyer','logistician'],subject:'anna',active:false})).toBe(5);
  expect(released(p,{name:'Анна',roles:['buyer','logistician'],subject:' anna-2 ',active:true})).toBe(5);
  expect(released({...p,subject:null},{name:'Анна',roles:['buyer','logistician'],subject:'  ',active:true})).toBe(0);
  expect(released({...p,active:false},{name:'Анна',roles:[],subject:'',active:false})).toBe(0);
 });
 it('finds by every word of name or role',()=>{
  const x={name:'Анна Петрова',role_names:['Закупщик','Логист']};
  expect(matches(x,'анна логист')).toBe(true);
  expect(matches(x,'  ')).toBe(true);
  expect(matches(x,'анна дизайнер')).toBe(false);
 });
});
