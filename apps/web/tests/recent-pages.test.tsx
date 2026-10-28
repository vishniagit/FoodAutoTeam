import {act,renderHook} from '@testing-library/react';
import {beforeEach,describe,expect,it} from 'vitest';
import {rememberPage,useRecentPages} from '../lib/recentPages';

beforeEach(()=>localStorage.clear());
describe('recent pages',()=>{
 it('keeps the latest six, newest first, without duplicates',()=>{
  const {result}=renderHook(()=>useRecentPages());
  act(()=>{for(let i=1;i<=7;i++)rememberPage({href:'/p'+i,label:'P'+i});rememberPage({href:'/p3',label:'P3'});});
  expect(result.current.map(p=>p.href)).toEqual(['/p3','/p7','/p6','/p5','/p4','/p2']);
 });
 it('ignores broken storage',()=>{
  localStorage.setItem('fat-recent-pages','{not json');
  const {result}=renderHook(()=>useRecentPages());
  expect(result.current).toEqual([]);
 });
});
