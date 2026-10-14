import {describe,expect,it} from 'vitest';
import {days,lines,schedule} from '../features/team/Processes';
describe('team processes',()=>{
 it('puts step deadlines one after another',()=>{
  expect(schedule([{days:1},{days:2},{days:0}],'2026-10-30')).toEqual(['2026-10-31','2026-11-02','2026-11-02']);
  expect(schedule([],'2026-10-30')).toEqual([]);
 });
 it('turns a text area into checklist items',()=>{
  expect(lines('- Накладная\n\n2. Срок годности\n • Маркировка  ')).toEqual(['Накладная','Срок годности','Маркировка']);
 });
 it('says days in Russian',()=>{
  expect([0,1,2,5,11,21,22,25,112].map(days)).toEqual(['в тот же день','1 день','2 дня','5 дней','11 дней','21 день','22 дня','25 дней','112 дней']);
 });
});
