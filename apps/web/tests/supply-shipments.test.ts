import {describe,expect,it} from 'vitest';
import {progress,remaining} from '../features/supply/Shipments';
describe('shipments',()=>{
 it('shows sent and accepted shares of the plan',()=>{
  expect(progress({planned_units:100,sent_units:60,accepted_units:58})).toEqual({sent:60,accepted:58});
  expect(progress({planned_units:3,sent_units:1,accepted_units:0})).toEqual({sent:33,accepted:0});
  expect(progress({planned_units:0,sent_units:0,accepted_units:0})).toEqual({sent:0,accepted:0});
 });
 it('defaults the next record to what is left',()=>{
  const p={planned_units:100,sent_units:60,accepted_units:58};
  expect(remaining(p,'sent')).toBe(40);
  expect(remaining(p,'accepted')).toBe(2);
 });
});
