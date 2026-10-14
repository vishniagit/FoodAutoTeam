import {describe,expect,it} from 'vitest';
import {margin,score} from '../features/products/Ideas';
describe('idea recalculation',()=>{
 it('margin after the marketplace fee',()=>{expect(margin('250','90','30')).toBe(34);expect(margin('200','120','30')).toBe(10);expect(margin('1 000,50','500','0')).toBe(50.02);expect(margin('0','10','30')).toBeNull();expect(margin('abc','1','1')).toBeNull();});
 it('weighted score with a negative weight',()=>{const w=[{key:'demand_growth',weight:25},{key:'fit',weight:25},{key:'season_risk',weight:-20}];expect(score({demand_growth:8,fit:10,season_risk:5},w)).toBe(35);expect(score({},w)).toBe(0);});
});
