import {test} from 'node:test';
import assert from 'node:assert/strict';
import {check} from './colors.mjs';

test('fixed colours and !important may only shrink',()=>{
 const baseline={hex:{'ui/a.css':2},important:{'ui/a.css':1}};
 assert.deepEqual(check({hex:{'ui/a.css':1},important:{}},baseline),[]);
 assert.equal(check({hex:{'ui/a.css':3},important:{}},baseline).length,1);
 assert.match(check({hex:{'features/new.css':1},important:{}},baseline)[0],/allowed 0/);
 assert.match(check({hex:{},important:{'ui/a.css':2}},baseline)[0],/!important 2, allowed 1/);
});
