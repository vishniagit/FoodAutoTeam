'use client';
import {useLayoutEffect,useRef,useState} from 'react';
import {BrowserEANScannerController,type ScannerState} from '../lib/browserEANScanner';
type Props={sessionKey:string;disabled?:boolean;onCode:(code:string)=>void;onActive:(active:boolean)=>void};
export function BrowserEANScanner(props:Props){return <ScannerSession key={props.sessionKey} {...props}/>;}
function ScannerSession({disabled,onCode,onActive}:Props){
 const video=useRef<HTMLVideoElement>(null),controller=useRef<BrowserEANScannerController|null>(null);
 const [state,setState]=useState<ScannerState>({active:false,message:'Камера работает только в браузере с поддержкой EAN-13 и защищённым соединением. Можно ввести код вручную.',error:false});
 useLayoutEffect(()=>{
  let current=true;const live=video,holder=controller;
  const scanner=new BrowserEANScannerController({secure:window.isSecureContext,detector:window.BarcodeDetector,
   getMedia:navigator.mediaDevices?.getUserMedia?()=>navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:'environment'},width:{ideal:1280},height:{ideal:720}}}):undefined,
   video:()=>live.current,now:()=>performance.now(),raf:callback=>window.requestAnimationFrame(callback),cancelRaf:id=>window.cancelAnimationFrame(id),timeout:(callback,ms)=>window.setTimeout(callback,ms),clearTimeout:id=>window.clearTimeout(id)},
   next=>{if(current){setState(next);onActive(next.active);}},code=>{if(current)onCode(code);});holder.current=scanner;
  const hide=()=>{if(document.visibilityState==='hidden')scanner.stop('Камера остановлена при скрытии страницы.');};const pagehide=()=>scanner.stop('Камера остановлена при уходе со страницы.');
  document.addEventListener('visibilitychange',hide);window.addEventListener('pagehide',pagehide);
  return()=>{current=false;document.removeEventListener('visibilitychange',hide);window.removeEventListener('pagehide',pagehide);scanner.destroy();if(holder.current===scanner)holder.current=null;};
 },[onCode,onActive]);
 return <section className="browser-ean-scanner" aria-label="Камера EAN-13"><p className={state.error?'error':'panel-note'} role={state.error?'alert':'status'}>{state.message}</p><video ref={video} muted playsInline aria-label="Локальное видео для EAN-13" hidden={!state.active}/><div className="scanner-actions">{!state.active?<button className="fat-button fat-button-secondary secondary" type="button" disabled={disabled} onClick={()=>void controller.current?.start()}>Считать EAN-13 камерой</button>:<button className="fat-button fat-button-secondary secondary" type="button" onClick={()=>controller.current?.stop()}>Остановить камеру</button>}</div></section>;
}
