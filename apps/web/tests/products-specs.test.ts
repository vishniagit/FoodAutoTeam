import {describe,expect,it} from 'vitest';
import {check,energy} from '../features/products/Specs';

describe('food information',()=>{
 it('counts energy from nutrients',()=>{
  expect(energy('10','20','45')).toBe(400);
  expect(energy('10,5','0','0')).toBe(42);
  expect(energy('','1','1')).toBe(null);
 });
 it('warns about impossible values',()=>{
  expect(check({energy_kcal:'400',protein_g:'10',fat_g:'20',carbs_g:'45'})).toEqual([]);
  expect(check({energy_kcal:'300',protein_g:'10',fat_g:'20',carbs_g:'45'})[0]).toContain('расходится с расчётом по БЖУ: 400 ккал');
  expect(check({energy_kcal:'',protein_g:'50',fat_g:'40',carbs_g:'20'})[0]).toContain('больше 100 г');
 });
});
