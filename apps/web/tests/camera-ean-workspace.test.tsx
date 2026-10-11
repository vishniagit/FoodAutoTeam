import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {BrowserEANScanner} from '../components/BrowserEANScanner';
import {ReceiptEvidenceWorkspace} from '../components/ReceiptEvidenceWorkspace';
import {api} from '../lib/api';
import type {BarcodeDetectorInstance,Detection} from '../lib/browserEANScanner';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api),notify=vi.fn();
const user:User={roles:['buyer'],permissions:['procurement.read','procurement.write'],role_names:{},demo:false};
const data={context:{receipt_id:'receipt',receipt_version:1,sku_version:1,sku_name:'Synthetic product',registered_ean:'4006381333931',lot:'LOT',received:10,defective:2,remaining:8,expires_on:'2030-01-01'},items:[],photos:[],can_record:true};
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
function mediaFixture(){
 const track:MediaStreamTrack=Object.assign(new EventTarget(),{contentHint:'',enabled:true,id:'synthetic-track',kind:'video',label:'Synthetic camera',muted:false,readyState:'live' as const,onended:null,onmute:null,onunmute:null,applyConstraints:async()=>{},clone:()=>track,getCapabilities:()=>({}),getConstraints:()=>({}),getSettings:()=>({}),stop:vi.fn<MediaStreamTrack['stop']>()});
 const stream:MediaStream=Object.assign(new EventTarget(),{active:true,id:'synthetic-stream',onaddtrack:null,onremovetrack:null,addTrack:vi.fn<MediaStream['addTrack']>(),removeTrack:vi.fn<MediaStream['removeTrack']>(),clone:()=>stream,getAudioTracks:()=>[],getTracks:()=>[track],getVideoTracks:()=>[track],getTrackById:(id:string)=>id===track.id?track:null});return {track,stream};
}
let h:ReturnType<typeof browser>,restoreMedia:PropertyDescriptor|undefined;
function browser(){
 const fixture=mediaFixture(),detect=vi.fn<BarcodeDetectorInstance['detect']>().mockResolvedValue([]),formats=vi.fn(async()=>['ean_13']),media=vi.fn(async()=>fixture.stream);
 class Detector {static getSupportedFormats=formats;detect=detect;}
 vi.stubGlobal('isSecureContext',true);vi.stubGlobal('BarcodeDetector',Detector);
 Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{getUserMedia:media}});
 vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue();vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});vi.spyOn(HTMLMediaElement.prototype,'readyState','get').mockReturnValue(2);
 let now=0,id=0;const frames=new Map<number,FrameRequestCallback>();vi.spyOn(performance,'now').mockImplementation(()=>now);
 vi.spyOn(window,'requestAnimationFrame').mockImplementation(callback=>{frames.set(++id,callback);return id;});vi.spyOn(window,'cancelAnimationFrame').mockImplementation(number=>{frames.delete(number);});
 async function tick(){await act(async()=>{now+=200;const callbacks=[...frames.values()];frames.clear();callbacks.forEach(callback=>callback(now));});}
 return {...fixture,detect,formats,media,frames,tick};
}
beforeEach(()=>{restoreMedia=Object.getOwnPropertyDescriptor(navigator,'mediaDevices');h=browser();request.mockReset();notify.mockReset();request.mockImplementation(async path=>path.endsWith('barcode-preview')?{matched:true,state:'matched',receipt_version:1,sku_version:1}:data);});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();if(restoreMedia)Object.defineProperty(navigator,'mediaDevices',restoreMedia);else Reflect.deleteProperty(navigator,'mediaDevices');});
async function start(){fireEvent.click(screen.getByRole('button',{name:'Считать EAN-13 камерой'}));await screen.findByText('Наведите камеру на один EAN-13. Видео не сохраняется.');}

describe('Explicit local camera and receipt verification',()=>{
 it('no capability or permission request on mount; unsupported browser keeps manual entry',async()=>{
  vi.stubGlobal('BarcodeDetector',undefined);render(<ReceiptEvidenceWorkspace user={user} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);
  expect(h.media).not.toHaveBeenCalled();expect(h.formats).not.toHaveBeenCalled();fireEvent.click(screen.getByRole('button',{name:'Считать EAN-13 камерой'}));await screen.findByText(/Сканирование камерой здесь не поддерживается/);expect(h.media).not.toHaveBeenCalled();expect(request).toHaveBeenCalledTimes(1);expect((screen.getByLabelText('EAN-13').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(false);
 });
 it('active camera blocks preview/save/source refresh; code clears old approval and requires explicit server check',async()=>{
  render(<ReceiptEvidenceWorkspace user={user} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);
  fireEvent.change(screen.getByLabelText('EAN-13'),{target:{value:'4006381333931'}});fireEvent.change(screen.getByLabelText('Основание'),{target:{value:'Manual evidence'}});fireEvent.click(screen.getByRole('button',{name:'Проверить EAN-13'}));await screen.findByText('EAN-13 совпадает с зарегистрированным товаром.');
  await start();const calls=request.mock.calls.length;expect((screen.getByLabelText('EAN-13').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
  expect((screen.getByRole('button',{name:'Сохранить доказательство'}) as HTMLButtonElement).disabled).toBe(true);expect((screen.getByRole('button',{name:'Обновить исходные данные'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Проверить EAN-13'}));fireEvent.click(screen.getByRole('button',{name:'Сохранить доказательство'}));fireEvent.click(screen.getByRole('button',{name:'Обновить исходные данные'}));expect(request).toHaveBeenCalledTimes(calls);
  expect(h.media).toHaveBeenCalledWith({audio:false,video:{facingMode:{ideal:'environment'},width:{ideal:1280},height:{ideal:720}}});
  h.detect.mockResolvedValue([{format:'ean_13',rawValue:'5901234123457'}]);await h.tick();expect((screen.getByLabelText('EAN-13') as HTMLInputElement).value).toBe('5901234123457');expect(h.track.stop).toHaveBeenCalledTimes(1);expect(screen.queryByText('EAN-13 совпадает с зарегистрированным товаром.')).toBeNull();expect(request).toHaveBeenCalledTimes(calls);
  fireEvent.click(screen.getByRole('button',{name:'Сохранить доказательство'}));await screen.findByText('Проверьте EAN-13 на текущей версии акта перед сохранением.');expect(request).toHaveBeenCalledTimes(calls);
  fireEvent.click(screen.getByRole('button',{name:'Проверить EAN-13'}));await screen.findByText('EAN-13 совпадает с зарегистрированным товаром.');expect(request.mock.calls.at(-1)).toEqual(['/receipt-evidence/receipt/barcode-preview','POST',{barcode:'5901234123457'}]);expect(request.mock.calls.some(call=>call[0].endsWith('/record'))).toBe(false);
 });
 it('denied permission restores manual controls and sends no POST',async()=>{
  h.media.mockRejectedValue(new DOMException('Denied','NotAllowedError'));render(<ReceiptEvidenceWorkspace user={user} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);fireEvent.click(screen.getByRole('button',{name:'Считать EAN-13 камерой'}));await screen.findByRole('alert');expect((screen.getByLabelText('EAN-13').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(false);expect(h.detect).not.toHaveBeenCalled();expect(request).toHaveBeenCalledTimes(1);
 });
 it('ambiguous and checksum-invalid detections never select a code or send preview',async()=>{
  render(<ReceiptEvidenceWorkspace user={user} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);await start();h.detect.mockResolvedValueOnce([{format:'ean_13',rawValue:'4006381333931'},{format:'ean_13',rawValue:'5901234123457'}]).mockResolvedValueOnce([{format:'ean_13',rawValue:'4006381333932'}]);await h.tick();expect(screen.getByText(/В кадре несколько кодов/)).toBeTruthy();await h.tick();expect((screen.getByLabelText('EAN-13') as HTMLInputElement).value).toBe('');expect(request).toHaveBeenCalledTimes(1);fireEvent.click(screen.getByRole('button',{name:'Остановить камеру'}));expect(h.track.stop).toHaveBeenCalledTimes(1);expect(h.frames.size).toBe(0);
 });
 it('equivalent new user object rejects late media and old decode after identity changes',async()=>{
  const old=deferred<MediaStream>();h.media.mockReturnValue(old.promise);const view=render(<ReceiptEvidenceWorkspace user={user} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);fireEvent.click(screen.getByRole('button',{name:'Считать EAN-13 камерой'}));await act(async()=>{});expect(h.media).toHaveBeenCalledTimes(1);
  view.rerender(<ReceiptEvidenceWorkspace user={{...user}} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);await act(async()=>old.resolve(h.stream));expect(h.track.stop).toHaveBeenCalledTimes(1);expect((screen.getByLabelText('EAN-13') as HTMLInputElement).value).toBe('');expect(h.detect).not.toHaveBeenCalled();expect(h.frames.size).toBe(0);
 });
 it('receipt version change rejects late native result and stops old tracks',async()=>{
  const late=deferred<Detection[]>();h.detect.mockReturnValue(late.promise);const view=render(<ReceiptEvidenceWorkspace user={user} receiptId="receipt" receiptVersion={1} notify={notify}/>);await screen.findByText(/Товар: Synthetic/);await start();await h.tick();view.rerender(<ReceiptEvidenceWorkspace user={user} receiptId="receipt" receiptVersion={2} notify={notify}/>);await screen.findByText(/Товар: Synthetic/);await act(async()=>late.resolve([{format:'ean_13',rawValue:'4006381333931'}]));expect(h.track.stop).toHaveBeenCalledTimes(1);expect((screen.getByLabelText('EAN-13') as HTMLInputElement).value).toBe('');expect(request.mock.calls.some(call=>call[1]==='POST')).toBe(false);
 });
 it('page hide and unmount stop tracks; normal disabled rerender does not restart detector',async()=>{
  const code=vi.fn(),active=vi.fn();const view=render(<BrowserEANScanner sessionKey="one" onCode={code} onActive={active}/>);await start();view.rerender(<BrowserEANScanner sessionKey="one" disabled onCode={code} onActive={active}/>);expect(h.track.stop).not.toHaveBeenCalled();expect(h.media).toHaveBeenCalledTimes(1);fireEvent(window,new Event('pagehide'));expect(h.track.stop).toHaveBeenCalledTimes(1);expect(h.frames.size).toBe(0);view.rerender(<BrowserEANScanner sessionKey="one" onCode={code} onActive={active}/>);await start();view.unmount();expect(h.track.stop).toHaveBeenCalledTimes(2);expect(h.frames.size).toBe(0);expect(code).not.toHaveBeenCalled();
 });
 it('hidden document stops camera and clears video without exporting frames',async()=>{
  const view=render(<BrowserEANScanner sessionKey="one" onCode={vi.fn()} onActive={vi.fn()}/>);await start();vi.spyOn(document,'visibilityState','get').mockReturnValue('hidden');fireEvent(document,new Event('visibilitychange'));expect(h.track.stop).toHaveBeenCalledTimes(1);expect(h.frames.size).toBe(0);const video=screen.getByLabelText('Локальное видео для EAN-13') as HTMLVideoElement;expect(video.srcObject).toBeNull();expect(video.hidden).toBe(true);view.unmount();
 });
});
