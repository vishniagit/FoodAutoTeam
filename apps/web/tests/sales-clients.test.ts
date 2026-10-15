import {describe,expect,it} from 'vitest';
import {planned,target} from '../features/sales/Clients';

const step=(id:string,due:string|null,open=true)=>({id,kind:'call',kind_name:'Звонок',text:'',at:'2030-01-01T10:00:00Z',who:null,task:due===null?null:{id:'t'+id,open,due}});
describe('customers and deals',()=>{
 it('finds the deal a task points at',()=>{
  const deals=[{id:'a',history:[step('s1','2030-01-02')]},{id:'b',history:[step('s2','2030-01-03')]}];
  expect(target(deals,'a')).toBe('a');expect(target(deals,undefined,'s2')).toBe('b');expect(target(deals)).toBe(undefined);
 });
 it('lists open planned steps, nearest first',()=>{
  expect(planned({history:[step('x','2030-02-01'),step('y','2030-01-05'),step('z','2030-01-01',false),step('n',null)]}).map(s=>s.id)).toEqual(['y','x']);
 });
});
