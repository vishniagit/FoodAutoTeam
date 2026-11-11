import {describe,expect,it} from 'vitest';
import {funnelNote,LAUNCH} from '../features/products/Pipeline';

describe('new products funnel',()=>{
 it('sums up the start of sales and stuck stages',()=>{
  expect(funnelNote({selling:{unknown:0,going:3,one_channel:0,falling:0,waiting:0,stalled:3},stuck:1})).toBe('Старт продаж: 6 (продажи остановились — 3) · застряли на стадии — 1');
  expect(funnelNote({selling:{unknown:0,going:2,one_channel:0,falling:0,waiting:0,stalled:0},stuck:0})).toBe('Старт продаж: 2');
  expect(funnelNote({})).toBe('');expect(LAUNCH.waiting).toBe('Ждёт первой продажи');
 });
});
