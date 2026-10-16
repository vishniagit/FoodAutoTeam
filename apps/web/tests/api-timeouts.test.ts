import {afterEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
afterEach(()=>{vi.unstubAllGlobals();vi.useRealTimers();});
it('bounds a stuck request and aborts it without an automatic write retry',async()=>{
 vi.useFakeTimers();let aborted=false;
 const fetch=vi.fn((_url:string,options:RequestInit)=>new Promise((_resolve,reject)=>{
  options.signal!.addEventListener('abort',()=>{aborted=true;reject(new DOMException('Aborted','AbortError'));});
 }));vi.stubGlobal('fetch',fetch);
 const result=api('/design/test','POST',{value:1},{timeoutMs:100}).catch(error=>error.message);
 await vi.advanceTimersByTimeAsync(100);
 expect(await result).toContain('Сервер не ответил вовремя');expect(aborted).toBe(true);expect(fetch).toHaveBeenCalledTimes(1);
});
it('aborts a read when its screen is closed and clears its timer',async()=>{
 vi.useFakeTimers();const controller=new AbortController();
 vi.stubGlobal('fetch',vi.fn((_url:string,options:RequestInit)=>new Promise((_resolve,reject)=>{
  options.signal!.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')));
 })));
 const result=api('/design/test','GET',undefined,{signal:controller.signal,timeoutMs:100}).catch(error=>error.name);
 controller.abort();expect(await result).toBe('AbortError');expect(vi.getTimerCount()).toBe(0);
});
