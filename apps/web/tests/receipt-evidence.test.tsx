import {act,fireEvent,render,screen} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {ReceiptEvidenceWorkspace} from '../components/ReceiptEvidenceWorkspace';
import {Operations} from '../components/Operations';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api),notify=vi.fn();
const member=(write=true):User=>({roles:[write?'buyer':'finance'],permissions:['procurement.read',...(write?['procurement.write']:[])],role_names:{},demo:false});
function data(version=1){return {context:{receipt_id:'receipt',receipt_version:version,sku_version:1,sku_name:'Synthetic product',registered_ean:'4006381333931',lot:'LOT',received:10,defective:2,remaining:8,expires_on:'2030-01-01'},items:[],photos:[],can_record:true};}
const frozen={id:'evidence',attachment_id:'photo',note:'Manual source',created_at:'2030-01-01',snapshot:{...data(2).context,barcode:'4006381333931',barcode_verified:true}};
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
async function fill(){await screen.findByText(/Товар: Synthetic/);fireEvent.change(screen.getByLabelText('EAN-13'),{target:{value:'4006381333931'}});fireEvent.change(screen.getByLabelText('Основание'),{target:{value:'Manual source'}});}
async function preview(){fireEvent.click(screen.getByRole('button',{name:'Проверить EAN-13'}));await screen.findByText('EAN-13 совпадает с зарегистрированным товаром.');}
beforeEach(()=>{request.mockReset();notify.mockReset();});

describe('Ручное доказательство приёмки',()=>{
 it('read-only не предлагает запись, не выводит финансовый payload, фото скачивается только ссылкой',async()=>{
  request.mockResolvedValue({...data(),items:[frozen],cost:'secret-cost',financials:{profit:'secret-profit'}});
  render(<ReceiptEvidenceWorkspace user={member(false)} receiptId="receipt" notify={notify}/>);
  await screen.findByText(/Товар: Synthetic/);expect(screen.queryByLabelText('EAN-13')).toBeNull();expect(screen.queryByText('secret-cost')).toBeNull();expect(screen.queryByText('secret-profit')).toBeNull();
  expect(screen.getByRole('link',{name:'Скачать фото доказательства'}).getAttribute('href')).toBe('/api/receipt-evidence/receipt/photos/photo/download');
  expect(request).toHaveBeenCalledTimes(1);expect(request.mock.calls[0][1]).toBeUndefined();
 });
 it('требует ручной preview и сбрасывает его при изменении кода',async()=>{
  request.mockImplementation(async(path)=>path.endsWith('barcode-preview')?{matched:true,state:'matched',receipt_version:1,sku_version:1}:data());
  render(<ReceiptEvidenceWorkspace user={member()} receiptId="receipt" notify={notify}/>);await fill();
  fireEvent.click(screen.getByRole('button',{name:'Сохранить доказательство'}));await screen.findByRole('alert');expect(request.mock.calls.some(call=>call[0].endsWith('/record'))).toBe(false);
  await preview();fireEvent.change(screen.getByLabelText('EAN-13'),{target:{value:'5901234123457'}});
  fireEvent.click(screen.getByRole('button',{name:'Сохранить доказательство'}));expect(request.mock.calls.some(call=>call[0].endsWith('/record'))).toBe(false);
 });
 it('CAS ошибка сохраняет точный payload и ключ для повтора, затем показывает актуальный акт отдельно от старого снимка',async()=>{
  let records=0;request.mockImplementation(async(path)=>{if(path.endsWith('barcode-preview'))return {matched:true,state:'matched',receipt_version:1,sku_version:1};if(path.endsWith('/record')){if(++records===1)throw new Error('Акт или SKU изменился');return {evidence:frozen,replayed:true};}return data(records>1?7:1);});
  render(<ReceiptEvidenceWorkspace user={member()} receiptId="receipt" notify={notify}/>);await fill();await preview();
  fireEvent.click(screen.getByRole('button',{name:'Сохранить доказательство'}));await screen.findByText('Акт или SKU изменился');
  expect((screen.getByLabelText('Основание').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Повторить сохранение с тем же ключом'}));await screen.findByText('Сохранён снимок версии 2.');await screen.findByText(/версия акта 7/);
  const calls=request.mock.calls.filter(call=>call[0].endsWith('/record'));expect(calls).toHaveLength(2);expect(calls[1][2]).toEqual(calls[0][2]);expect(calls[0][2]).toMatchObject({receipt_version:1,sku_version:1,barcode:'4006381333931',note:'Manual source'});expect(notify).toHaveBeenCalledWith('Повтор подтверждён: исходное доказательство сохранено');
 });
 it('не принимает плохой файл и не вызывает запись автоматически',async()=>{
  request.mockResolvedValue(data());render(<ReceiptEvidenceWorkspace user={member()} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);
  fireEvent.change(screen.getByLabelText('Фото PNG/JPEG'),{target:{files:[new File(['<svg/>'],'bad.svg',{type:'image/svg+xml'})]}});
  expect(await screen.findByText('Выберите PNG/JPEG размером до 5 МиБ.')).toBeTruthy();expect(request).toHaveBeenCalledTimes(1);
  fireEvent.change(screen.getByLabelText('Основание'),{target:{value:'Manual source'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить доказательство'}));expect(request.mock.calls.some(call=>call[0].endsWith('/record'))).toBe(false);
 });
 it('поздний ответ старой личности и версии не возвращает данные и ссылку',async()=>{
  const old=deferred<unknown>();request.mockImplementation(path=>path.includes('/old')?old.promise:Promise.resolve(data(3)));
  const view=render(<ReceiptEvidenceWorkspace user={member()} receiptId="old" receiptVersion={1} notify={notify}/>);
  view.rerender(<ReceiptEvidenceWorkspace user={member(false)} receiptId="receipt" receiptVersion={3} notify={notify}/>);await screen.findByText(/версия акта 3/);
  await act(async()=>old.resolve({...data(),items:[{...frozen,note:'Private old evidence'}]}));expect(screen.queryByText(/Private old evidence/)).toBeNull();expect(screen.queryByRole('link')).toBeNull();expect(screen.queryByLabelText('EAN-13')).toBeNull();
 });
 it('поздний ответ записи после смены роли не вызывает notify и не раскрывает доказательство',async()=>{
  const old=deferred<unknown>();request.mockImplementation(path=>path.endsWith('/record')?old.promise:Promise.resolve(path.endsWith('barcode-preview')?{matched:true,state:'matched',receipt_version:1,sku_version:1}:data()));
  const view=render(<ReceiptEvidenceWorkspace user={member()} receiptId="receipt" notify={notify}/>);await fill();await preview();fireEvent.click(screen.getByRole('button',{name:'Сохранить доказательство'}));
  view.rerender(<ReceiptEvidenceWorkspace user={{...member(false),permissions:[]}} receiptId="receipt" notify={notify}/>);
  await act(async()=>old.resolve({evidence:frozen,replayed:false}));expect(screen.getByText('Нет доступа к доказательствам приёмки.')).toBeTruthy();expect(notify).not.toHaveBeenCalled();expect(screen.queryByRole('link')).toBeNull();
 });
 it('валидное выбранное фото сохраняет только ручные данные без barcode/камеры и автоматической записи',async()=>{
  request.mockImplementation(async(path)=>path.endsWith('/record')?{evidence:{...frozen,snapshot:{...frozen.snapshot,barcode:null,barcode_verified:false}},replayed:false}:data());
  render(<ReceiptEvidenceWorkspace user={member()} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);
  fireEvent.change(screen.getByLabelText('Фото PNG/JPEG'),{target:{files:[new File(['synthetic image bytes'],'photo.png',{type:'image/png'})]}});
  await screen.findByText('Выбрано: photo.png');expect(request).toHaveBeenCalledTimes(1);
  fireEvent.change(screen.getByLabelText('Основание'),{target:{value:'Manual photo observation'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить доказательство'}));await screen.findByText('Сохранён снимок версии 2.');
  const call=request.mock.calls.find(call=>call[0].endsWith('/record'));expect(call?.[2]).toMatchObject({file_name:'photo.png',mime_type:'image/png',receipt_version:1,sku_version:1,note:'Manual photo observation'});expect(call?.[2]).not.toHaveProperty('barcode');expect(call?.[2]).toHaveProperty('content_base64',btoa('synthetic image bytes'));
 });
 it('смена выбранной версии акта очищает старые доказательства и отклоняет запоздалый ответ',async()=>{
  const old=deferred<unknown>();request.mockReturnValueOnce(old.promise).mockResolvedValue(data(5));
  const view=render(<ReceiptEvidenceWorkspace user={member()} receiptId="receipt" receiptVersion={1} notify={notify}/>);
  view.rerender(<ReceiptEvidenceWorkspace user={member()} receiptId="receipt" receiptVersion={5} notify={notify}/>);await screen.findByText(/версия акта 5/);
  await act(async()=>old.resolve({...data(),items:[{...frozen,note:'Stale version note'}]}));expect(screen.queryByText(/Stale version note/)).toBeNull();expect(screen.queryByRole('link')).toBeNull();expect(screen.getByLabelText('Основание').textContent).toBe('');
 });
 it('незавершённое чтение фото блокирует запись; поздний FileReader после смены пользователя игнорируется',async()=>{
  let finish:(()=>void)|undefined;
  class Reader {result:string|null=null;onload:(()=>void)|null=null;onerror:(()=>void)|null=null;readAsDataURL(){finish=()=>{this.result='data:image/png;base64,cGhvdG8=';this.onload?.();};}}
  vi.stubGlobal('FileReader',Reader);request.mockResolvedValue(data());
  try{
   const view=render(<ReceiptEvidenceWorkspace user={member()} receiptId="receipt" notify={notify}/>);await screen.findByText(/Товар: Synthetic/);
   fireEvent.change(screen.getByLabelText('Фото PNG/JPEG'),{target:{files:[new File(['photo'],'photo.png',{type:'image/png'})]}});
   expect(screen.getByText('Чтение фото…')).toBeTruthy();expect((screen.getByRole('button',{name:'Сохранить доказательство'}) as HTMLButtonElement).disabled).toBe(true);
   view.rerender(<ReceiptEvidenceWorkspace user={{...member(false),permissions:[]}} receiptId="receipt" notify={notify}/>);
   await act(async()=>finish?.());expect(screen.queryByText('Выбрано: photo.png')).toBeNull();expect(request.mock.calls.some(call=>call[0].endsWith('/record'))).toBe(false);
  }finally{vi.unstubAllGlobals();}
 });
 it('новая сессия той же учётной записи с равными ролями сбрасывает прежний запрос',async()=>{
  const old=deferred<unknown>(),user=member();request.mockReturnValueOnce(old.promise).mockResolvedValue(data(6));
  const view=render(<ReceiptEvidenceWorkspace user={user} receiptId="receipt" receiptVersion={1} notify={notify}/>);
  view.rerender(<ReceiptEvidenceWorkspace user={{...user}} receiptId="receipt" receiptVersion={1} notify={notify}/>);await screen.findByText(/версия акта 6/);
  await act(async()=>old.resolve({...data(),items:[{...frozen,note:'Old session proof'}]}));expect(screen.queryByText(/Old session proof/)).toBeNull();expect(screen.queryByRole('link')).toBeNull();expect(request).toHaveBeenCalledTimes(2);
 });
 it('Operations не показывает старую строку после замены User равным новым объектом',async()=>{
  const old=deferred<unknown>(),user=member();request.mockReturnValueOnce(old.promise).mockResolvedValue([]);
  const view=render(<Operations section="suppliers" user={user} skus={[]} notify={notify} onChange={async()=>{}}/>);
  view.rerender(<Operations section="suppliers" user={{...user}} skus={[]} notify={notify} onChange={async()=>{}}/>);
  await act(async()=>old.resolve([{id:'old-supplier',name:'Private old supplier',status:'found'}]));expect(screen.queryByText('Private old supplier')).toBeNull();expect(request.mock.calls.filter(call=>call[0]==='/suppliers')).toHaveLength(2);
 });
 it('Operations передаёт фактический receipt id из партий, а не id заказа/SKU',async()=>{
  request.mockImplementation(async(path)=>{if(path==='/inventory/lots')return [{id:'real-receipt',version:4,sku_id:'sku',order_id:'order',lot:'LOT'}];if(path==='/receipt-evidence/real-receipt')return data(4);return [];});
  render(<Operations section="procurement" user={member()} skus={[]} notify={notify} onChange={async()=>{}}/>);
  fireEvent.click(screen.getByRole('button',{name:'Остатки по партиям'}));fireEvent.click(await screen.findByRole('button',{name:'Фото и EAN-13 акта'}));await screen.findByText(/версия акта 4/);
  expect(request).toHaveBeenCalledWith('/receipt-evidence/real-receipt');expect(request.mock.calls.some(call=>call[0]==='/receipt-evidence/order'||call[0]==='/receipt-evidence/sku')).toBe(false);
 });
});
