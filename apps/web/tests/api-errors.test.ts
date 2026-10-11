import {afterEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
afterEach(()=>vi.unstubAllGlobals());
it('preserves structured validation status for editable forms',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({detail:[{loc:['body','scenarios',0,'case_id'],msg:'Повторяющийся сценарий'}]}),{status:422,headers:{'Content-Type':'application/json'}})));
 await expect(api('/process-uat/plans','POST',{})).rejects.toMatchObject({status:422,message:'scenarios.0.case_id: Повторяющийся сценарий'});
});
it('keeps source conflict distinct from validation without exposing response bodies',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({detail:'Карта изменилась',internal:'private-debug'}),{status:409})));
 await expect(api('/process-uat/plans','POST',{})).rejects.toMatchObject({status:409,message:'Карта изменилась'});
});
it('preserves transport errors for exact idempotent retry rather than converting them to HTTP failures',async()=>{
 const error=new TypeError('Network unavailable');vi.stubGlobal('fetch',vi.fn(async()=>{throw error;}));await expect(api('/process-uat/plans','POST',{})).rejects.toBe(error);
});
