/** Local experimental BarcodeDetector only. No frames, images or media leave this controller.
 * Primary specs: https://wicg.github.io/shape-detection-api/
 * https://www.w3.org/TR/mediacapture-streams/
 */
export type Detection={format:string;rawValue:string};
export interface BarcodeDetectorInstance{detect(source:HTMLVideoElement):Promise<Detection[]>}
export interface BarcodeDetectorFactory{new(options:{formats:string[]}):BarcodeDetectorInstance;getSupportedFormats():Promise<string[]>}
declare global {interface Window{BarcodeDetector?:BarcodeDetectorFactory}}
export type ScannerState={active:boolean;message:string;error:boolean};
export type ScannerEnvironment={secure:boolean;detector?:BarcodeDetectorFactory;getMedia?:()=>Promise<MediaStream>;video:()=>HTMLVideoElement|null;now:()=>number;raf:(callback:FrameRequestCallback)=>number;cancelRaf:(handle:number)=>void;timeout:(callback:()=>void,ms:number)=>number;clearTimeout:(handle:number)=>void};
export function validEAN13(code:string):boolean{
 if(!/^[0-9]{13}$/.test(code))return false;let sum=0;for(let i=0;i<12;i++)sum+=(code.charCodeAt(i)-48)*(i%2===0?1:3);return (10-sum%10)%10===code.charCodeAt(12)-48;
}
export class BrowserEANScannerController{
 private generation=0;private stream:MediaStream|null=null;private frame:number|null=null;private deadline:number|null=null;private running=false;private destroyed=false;private detecting=false;private lastDetection=-Infinity;
 private ended:()=>void;
 constructor(private environment:ScannerEnvironment,private onState:(state:ScannerState)=>void,private onCode:(code:string)=>void){this.ended=()=>this.stop('Камера отключена. Введите EAN-13 вручную.');}
 private state(message:string,error=false){this.onState({active:this.running,message,error});}
 private current(token:number){return !this.destroyed&&this.running&&this.generation===token;}
 stop(message='Камера остановлена.',error=false){
  this.generation++;this.running=false;
  if(this.frame!==null){this.environment.cancelRaf(this.frame);this.frame=null;}
  if(this.deadline!==null){this.environment.clearTimeout(this.deadline);this.deadline=null;}
  if(this.stream){for(const track of this.stream.getTracks()){track.removeEventListener('ended',this.ended);track.stop();}this.stream=null;}
  const video=this.environment.video();if(video){if(video.srcObject)video.pause();video.srcObject=null;}
  this.state(message,error);
 }
 destroy(){this.destroyed=true;this.stop();}
 async start():Promise<void>{
  if(this.destroyed||this.running)return;
  const env=this.environment;
  if(!env.secure||!env.getMedia||!env.detector){this.state('Сканирование камерой здесь не поддерживается. Введите EAN-13 вручную.');return;}
  this.running=true;this.lastDetection=-Infinity;const token=++this.generation;this.state('Проверка поддержки EAN-13…');
  this.deadline=env.timeout(()=>{if(this.current(token))this.stop('Сканирование завершено через 60 секунд. Введите код вручную или повторите.',true);},60000);
  try{
   const formats=await env.detector.getSupportedFormats();if(!this.current(token))return;
   if(!formats.includes('ean_13')){this.stop('Браузер не поддерживает EAN-13. Введите код вручную.');return;}
   const detector=new env.detector({formats:['ean_13']});this.state('Разрешите камеру только для чтения EAN-13.');
   const stream=await env.getMedia();if(!this.current(token)){for(const track of stream.getTracks())track.stop();return;}
   this.stream=stream;for(const track of stream.getTracks())track.addEventListener('ended',this.ended);
   const video=env.video();if(!video){this.stop('Окно камеры закрыто.');return;}
   video.srcObject=stream;await video.play();if(!this.current(token))return;
   this.state('Наведите камеру на один EAN-13. Видео не сохраняется.');this.schedule(token,detector);
  }catch{if(this.current(token))this.stop('Камера недоступна или разрешение отклонено. Введите EAN-13 вручную.',true);}
 }
 private schedule(token:number,detector:BarcodeDetectorInstance){
  if(!this.current(token))return;
  this.frame=this.environment.raf(()=>{this.frame=null;void this.scan(token,detector);});
 }
 private async scan(token:number,detector:BarcodeDetectorInstance){
  if(!this.current(token))return;const video=this.environment.video();const now=this.environment.now();
  if(!video||video.readyState<2||this.detecting||now-this.lastDetection<200){this.schedule(token,detector);return;}
  this.detecting=true;this.lastDetection=now;
  try{
   const codes=await detector.detect(video);if(!this.current(token))return;
   if(codes.length>1){this.state('В кадре несколько кодов. Наведите камеру только на один EAN-13.');}
   else if(codes.length===1){const code=codes[0];if(code.format==='ean_13'&&validEAN13(code.rawValue)){this.stop('EAN-13 считан локально. Теперь проверьте его по зарегистрированному товару.');this.onCode(code.rawValue);return;}
    this.state('Код не является корректным EAN-13. Наведите камеру заново или введите вручную.');}
  }catch{if(this.current(token)){this.stop('Не удалось прочитать EAN-13. Введите код вручную.',true);return;}}
  finally{this.detecting=false;}
  this.schedule(token,detector);
 }
}
