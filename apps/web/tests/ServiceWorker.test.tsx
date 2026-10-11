import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {resolve} from 'node:path';
import {describe,expect,it,vi} from 'vitest';

// VM contracts verify worker event handling without claiming a browser/PWA installation.
function worker(){
 const handlers=new Map<string,(event:unknown)=>void>();
 const addAll=vi.fn<(assets:string[])=>Promise<void>>(async()=>{}),remove=vi.fn<(key:string)=>Promise<boolean>>(async()=>true),match=vi.fn<(url:string)=>Promise<{offline:boolean}>>(async()=>({offline:true})),fetch=vi.fn<(request:unknown)=>Promise<{network:boolean}>>(async()=>({network:true}));
 const caches={open:vi.fn<(key:string)=>Promise<{addAll:typeof addAll}>>(async()=>({addAll})),keys:vi.fn(async()=>['slimteam-shell-v0','slimteam-shell-v1','other-app-private','slimteam-shell-vendor','slimteam-shell-v1-export']),delete:remove,match};
 const clients={claim:vi.fn(async()=>{})};
 runInNewContext(readFileSync(resolve(process.cwd(),'public/sw.js'),'utf8'),{self:{addEventListener:(name:string,handler:(event:unknown)=>void)=>handlers.set(name,handler),skipWaiting:vi.fn(),clients},caches,fetch});
 async function lifecycle(name:string){let work:Promise<unknown>|undefined;handlers.get(name)?.({waitUntil:(promise:Promise<unknown>)=>{work=promise;}});await work;}
 async function request(mode:string,url:string){let response:Promise<unknown>|undefined;handlers.get('fetch')?.({request:{mode,url},respondWith:(promise:Promise<unknown>)=>{response=promise;}});return response?await response:undefined;}
 return {caches,addAll,remove,match,fetch,clients,lifecycle,request};
}

describe('service worker cache ownership and private data policy',()=>{
 it('installs only the public offline shell and icon',async()=>{
  const sw=worker();await sw.lifecycle('install');
  expect(sw.caches.open).toHaveBeenCalledWith('slimteam-shell-v1');
  expect(sw.addAll).toHaveBeenCalledTimes(1);expect([...sw.addAll.mock.calls[0][0]]).toEqual(['/offline.html','/icon-192.png']);
 });
 it('removes only an older numeric Slim Team shell version',async()=>{
  const sw=worker();await sw.lifecycle('activate');
  expect(sw.remove.mock.calls).toEqual([['slimteam-shell-v0']]);expect(sw.clients.claim).toHaveBeenCalledTimes(1);
 });
 it('never puts authenticated navigation responses in a cache',async()=>{
  const sw=worker();expect(await sw.request('navigate','https://team.test/')).toEqual({network:true});
  expect(sw.fetch).toHaveBeenCalledTimes(1);expect(sw.caches.open).not.toHaveBeenCalled();expect(sw.match).not.toHaveBeenCalled();
 });
 it('does not intercept authenticated API or private media subresources',async()=>{
  const sw=worker();
  expect(await sw.request('cors','https://team.test/api/finance')).toBeUndefined();
  expect(await sw.request('no-cors','https://team.test/api/design/assets/private/image')).toBeUndefined();
  expect(sw.fetch).not.toHaveBeenCalled();expect(sw.caches.open).not.toHaveBeenCalled();expect(sw.match).not.toHaveBeenCalled();
 });
 it('returns only the static offline document after a failed navigation',async()=>{
  const sw=worker();sw.fetch.mockRejectedValueOnce(new Error('offline'));
  expect(await sw.request('navigate','https://team.test/private')).toEqual({offline:true});
  expect(sw.match).toHaveBeenCalledWith('/offline.html');expect(sw.caches.open).not.toHaveBeenCalled();
 });
});
