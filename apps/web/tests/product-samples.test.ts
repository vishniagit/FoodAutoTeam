import {describe,expect,it} from 'vitest';
import {criteria,CRITERIA} from '../features/products/Samples';
describe('sample criteria',()=>{
 it('one per line, trimmed, without blanks or repeats',()=>{expect(criteria(' Вкус \n\nвкус\nУпаковка\n')).toEqual(['Вкус','Упаковка']);expect(criteria(CRITERIA)).toHaveLength(3);expect(criteria('  \n ')).toEqual([]);});
});
