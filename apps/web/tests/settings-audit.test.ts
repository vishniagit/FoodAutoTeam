import {describe,expect,it} from 'vitest';
import {byDay,params} from '../features/settings/Audit';

describe('audit log',()=>{
 it('groups records by day keeping order',()=>{
  const g=byDay([{at:'2026-10-15T09:00:00Z',n:1},{at:'2026-10-15T08:00:00Z',n:2},{at:'2026-10-13T08:00:00Z',n:3}]);
  expect(g.map(x=>x.items.map(i=>i.n))).toEqual([[1,2],[3]]);
 });
 it('builds the query',()=>{
  expect(params({people:true,area:'',days:30,q:'  '})).toBe('people=true&days=30');
  expect(params({people:false,area:'supply',days:7,q:'договор'},'2026-10-01T00:00:00+00:00')).toBe('people=false&days=7&area=supply&q=%D0%B4%D0%BE%D0%B3%D0%BE%D0%B2%D0%BE%D1%80&before=2026-10-01T00%3A00%3A00%2B00%3A00');
 });
});
