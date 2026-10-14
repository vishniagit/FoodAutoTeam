import {describe,expect,it} from 'vitest';
import {unitCost} from '../features/supply/Suppliers';
const base={quantity:'100',unit_price:'2,50',exchange_rate:'90',shipping:'1000',duties:'',tax:'',certification:''};
describe('quote unit cost',()=>{
 it('price at the rate plus batch costs per unit',()=>{expect(unitCost(base)).toBe(235);expect(unitCost({...base,duties:'500',tax:'1 000'})).toBe(250);});
 it('nothing until quantity, price and rate are set',()=>{expect(unitCost({...base,quantity:'0'})).toBeNull();expect(unitCost({...base,unit_price:''})).toBeNull();expect(unitCost({...base,exchange_rate:'0'})).toBeNull();});
});
