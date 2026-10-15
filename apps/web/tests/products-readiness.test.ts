import {describe,expect,it} from 'vitest';
import {failing} from '../features/products/Readiness';

describe('product readiness',()=>{
 const c=(key:string,ok:boolean)=>({key,ok,note:'',href:''});
 const items=[{sku_id:'a',name:'A',code:'',checks:[c('specs',true),c('documents',false)],done:1,total:2},{sku_id:'b',name:'B',code:'',checks:[c('specs',true),c('documents',true)],done:2,total:2}];
 it('filters by a failing check',()=>{
  expect(failing(items,'documents').map(i=>i.sku_id)).toEqual(['a']);
  expect(failing(items,'specs')).toEqual([]);
  expect(failing(items,'open').map(i=>i.sku_id)).toEqual(['a']);
  expect(failing(items,'all')).toHaveLength(2);
 });
});
