export const PHOTOCRAFT_CHANNEL='foodautoteam.photocraft.v1';
export const MAX_UPLOAD=8*1024*1024;
export function isEditorMessage(event:MessageEvent,frame:Window|null,origin:string,documentId:string){
 const value=event.data;
 return !!frame&&event.source===frame&&event.origin===origin&&value?.channel===PHOTOCRAFT_CHANNEL&&(value.type==='ready'||value.documentId===documentId);
}
export async function normalizePhoto(blob:Blob):Promise<{png:string;bytes:ArrayBuffer;width:number;height:number}>{
 if(!['image/png','image/jpeg','image/webp'].includes(blob.type)||blob.size>32*1024*1024)throw Error('Выберите PNG, JPEG или WebP до 32 МБ.');
 const bitmap=await createImageBitmap(blob);
 try{
  if(bitmap.width<32||bitmap.height<32)throw Error('Изображение должно быть не меньше 32 × 32 пикселей.');
  const scale=Math.min(1,2000/bitmap.width,2000/bitmap.height);
  const canvas=document.createElement('canvas');canvas.width=Math.round(bitmap.width*scale);canvas.height=Math.round(bitmap.height*scale);
  if(canvas.width<32||canvas.height<32)throw Error('Слишком вытянутое изображение: короткая сторона после уменьшения должна быть от 32 пикселей.');
  const context=canvas.getContext('2d');if(!context)throw Error('Браузер не поддерживает обработку изображения.');
  context.drawImage(bitmap,0,0,canvas.width,canvas.height);
  const output=await new Promise<Blob>((resolve,reject)=>canvas.toBlob(value=>value?resolve(value):reject(Error('Не удалось подготовить PNG.')),'image/png'));
  if(output.size>MAX_UPLOAD)throw Error('PNG превышает 8 МБ. Уменьшите размер изображения в редакторе.');
  const bytes=await output.arrayBuffer();
  const png=canvas.toDataURL('image/png');
  return {png,bytes,width:canvas.width,height:canvas.height};
 }finally{bitmap.close();}
}
