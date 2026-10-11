import {describe,expect,it,vi} from 'vitest';
import {BrowserEANScannerController,validEAN13,type BarcodeDetectorInstance,type Detection,type ScannerEnvironment,type ScannerState} from '../lib/browserEANScanner';
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
function harness(){
 const track:MediaStreamTrack=Object.assign(new EventTarget(),{contentHint:'',enabled:true,id:'synthetic-track',kind:'video',label:'Synthetic camera',muted:false,readyState:'live' as const,onended:null,onmute:null,onunmute:null,applyConstraints:async()=>{},clone:()=>track,getCapabilities:()=>({}),getConstraints:()=>({}),getSettings:()=>({}),stop:vi.fn<MediaStreamTrack['stop']>()});
 const stream:MediaStream=Object.assign(new EventTarget(),{active:true,id:'synthetic-stream',onaddtrack:null,onremovetrack:null,addTrack:vi.fn<MediaStream['addTrack']>(),removeTrack:vi.fn<MediaStream['removeTrack']>(),clone:()=>stream,getAudioTracks:()=>[],getTracks:()=>[track],getVideoTracks:()=>[track],getTrackById:(id:string)=>id===track.id?track:null});
 const video=document.createElement('video');Object.defineProperty(video,'readyState',{value:2,configurable:true});video.play=vi.fn(async()=>{});video.pause=vi.fn();
 let now=0,id=0;const frames=new Map<number,FrameRequestCallback>(),timers=new Map<number,()=>void>(),states:ScannerState[]=[],codes:string[]=[];
 const detect=vi.fn<BarcodeDetectorInstance['detect']>().mockResolvedValue([]),formats=vi.fn(async()=>['ean_13']),media=vi.fn(async()=>stream),options:{formats:string[]}[]=[];
 class Detector {static getSupportedFormats=formats;constructor(value:{formats:string[]}){options.push(value);}detect=detect;}
 const env:ScannerEnvironment={secure:true,detector:Detector,getMedia:media,video:()=>video,now:()=>now,raf:cb=>{frames.set(++id,cb);return id;},cancelRaf:n=>{frames.delete(n);},timeout:cb=>{timers.set(++id,cb);return id;},clearTimeout:n=>{timers.delete(n);}};
 const controller=new BrowserEANScannerController(env,state=>states.push(state),code=>codes.push(code));
 async function tick(ms=200){now+=ms;const callbacks=[...frames.values()];frames.clear();for(const callback of callbacks)callback(now);await Promise.resolve();}
 return {env,controller,track,stream,video,states,codes,frames,timers,detect,formats,media,options,tick};
}

describe('Local native EAN-13 lifecycle',()=>{
 it('checks capability before media; no access before explicit start',async()=>{
  const h=harness();expect(h.formats).not.toHaveBeenCalled();expect(h.media).not.toHaveBeenCalled();await h.controller.start();expect(h.formats).toHaveBeenCalledTimes(1);expect(h.media).toHaveBeenCalledTimes(1);expect(h.options).toEqual([{formats:['ean_13']}]);expect(h.video.srcObject).toBe(h.stream);h.controller.destroy();
 });
 it('unsupported/insecure EAN fallback never requests permission',async()=>{
  for(const unsupported of ['insecure','no-detector','no-media','format'] as const){const h=harness();if(unsupported==='insecure')h.env.secure=false;if(unsupported==='no-detector')h.env.detector=undefined;if(unsupported==='no-media')h.env.getMedia=undefined;if(unsupported==='format')h.formats.mockResolvedValue(['qr_code']);await h.controller.start();expect(h.media).not.toHaveBeenCalled();expect(h.states.at(-1)?.active).toBe(false);expect(h.states.at(-1)?.message).toMatch(/вручную/);expect(h.timers.size).toBe(0);}
 });
 it('permission denied returns manual fallback, no decode/video data',async()=>{
  const h=harness();h.media.mockRejectedValue(new DOMException('denied','NotAllowedError'));await h.controller.start();expect(h.states.at(-1)?.message).toMatch(/разрешение отклонено/);expect(h.states.at(-1)?.active).toBe(false);expect(h.detect).not.toHaveBeenCalled();expect(h.video.srcObject).toBeNull();expect(h.timers.size).toBe(0);
 });
 it('exact one checksum-valid ASCII EAN fills input and stops tracks/RAF/timer',async()=>{
  const h=harness();h.detect.mockResolvedValue([{format:'ean_13',rawValue:'4006381333931'}]);await h.controller.start();await h.tick();expect(h.codes).toEqual(['4006381333931']);expect(h.track.stop).toHaveBeenCalledTimes(1);expect(h.video.srcObject).toBeNull();expect(h.frames.size).toBe(0);expect(h.timers.size).toBe(0);expect(h.states.at(-1)?.active).toBe(false);
 });
 it('multiple/invalid/mislabeled codes never auto-select',async()=>{
  const h=harness();h.detect.mockResolvedValueOnce([{format:'ean_13',rawValue:'4006381333931'},{format:'ean_13',rawValue:'5901234123457'}]).mockResolvedValueOnce([{format:'ean_13',rawValue:'4006381333932'}]).mockResolvedValueOnce([{format:'qr_code',rawValue:'4006381333931'}]);await h.controller.start();await h.tick();expect(h.states.at(-1)?.message).toMatch(/несколько кодов/);await h.tick();await h.tick();expect(h.codes).toEqual([]);expect(h.track.stop).not.toHaveBeenCalled();h.controller.destroy();
 });
 it('decode rate is capped at five/sec with no overlapping promises',async()=>{
  const h=harness(),old=deferred<Detection[]>();h.detect.mockReturnValueOnce(old.promise);await h.controller.start();await h.tick(1);await h.tick(1000);expect(h.detect).toHaveBeenCalledTimes(1);old.resolve([]);await Promise.resolve();await h.tick(1);expect(h.detect).toHaveBeenCalledTimes(2);await h.tick(100);expect(h.detect).toHaveBeenCalledTimes(2);await h.tick(100);expect(h.detect).toHaveBeenCalledTimes(3);h.controller.destroy();
 });
 it('late getUserMedia after stop/destroy immediately stops returned tracks',async()=>{
  for(const destroy of [false,true]){const h=harness(),old=deferred<MediaStream>();h.media.mockReturnValue(old.promise);const starting=h.controller.start();await Promise.resolve();if(destroy)h.controller.destroy();else h.controller.stop();old.resolve(h.stream);await starting;expect(h.track.stop).toHaveBeenCalledTimes(1);expect(h.video.srcObject).toBeNull();expect(h.codes).toEqual([]);expect(h.frames.size).toBe(0);}
 });
 it('late detect after stop is discarded; restart waits previous native call',async()=>{
  const h=harness(),old=deferred<Detection[]>();h.detect.mockReturnValueOnce(old.promise);await h.controller.start();await h.tick();h.controller.stop();await h.controller.start();await h.tick();expect(h.detect).toHaveBeenCalledTimes(1);old.resolve([{format:'ean_13',rawValue:'4006381333931'}]);await Promise.resolve();expect(h.codes).toEqual([]);h.detect.mockResolvedValue([]);await h.tick();expect(h.detect).toHaveBeenCalledTimes(2);h.controller.destroy();
 });
 it('bounded60s timeout cancels pending media and cleans delayed track',async()=>{
  const h=harness(),old=deferred<MediaStream>();h.media.mockReturnValue(old.promise);const starting=h.controller.start();await Promise.resolve();[...h.timers.values()].forEach(callback=>callback());expect(h.states.at(-1)?.message).toMatch(/60 секунд/);expect(h.states.at(-1)?.active).toBe(false);old.resolve(h.stream);await starting;expect(h.track.stop).toHaveBeenCalledTimes(1);expect(h.frames.size).toBe(0);expect(h.timers.size).toBe(0);
 });
 it('hardware ended event and native decode failure release resource',async()=>{
  const h=harness();await h.controller.start();h.track.dispatchEvent(new Event('ended'));expect(h.track.stop).toHaveBeenCalledTimes(1);expect(h.states.at(-1)?.active).toBe(false);const next=harness();next.detect.mockRejectedValue(new Error('native error'));await next.controller.start();await next.tick();expect(next.track.stop).toHaveBeenCalledTimes(1);expect(next.states.at(-1)?.message).toMatch(/вручную/);
 });
 it('validates checksum without accepting GS1/DataMatrix/scientific/Unicode input',()=>{
  expect(validEAN13('4006381333931')).toBe(true);for(const code of ['4006381333932','４００６３８１３３３９３１','4006381333931 ','(01)4006381333931','4e12',''])expect(validEAN13(code)).toBe(false);
 });
});
