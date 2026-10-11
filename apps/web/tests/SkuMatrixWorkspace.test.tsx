import {act,fireEvent,render,screen} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {SkuMatrixWorkspace} from '../components/SkuMatrixWorkspace';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const user:User={roles:['head'],permissions:['catalog.write'],role_names:{},demo:false};
class Reader {static instances:Reader[]=[];result:string|null=null;onload:(()=>void)|null=null;onerror:(()=>void)|null=null;constructor(){Reader.instances.push(this);}readAsDataURL(){}abort(){}finish(value:string){this.result='data:application/octet-stream;base64,'+value;this.onload?.();}}
const inspect={sheets:['Товары'],headers:['Код','Имя'],sample_rows:[]};
const row=(number=2)=>({row:number,facts:{code:'SKU-A'},candidates:[{sku_id:'a',sku_version:4,code:'SKU-A',name:'Товар',reasons:['exact_internal_code']}],links:[],defects:[],new_product_errors:[]});
const preview={source_sha256:'a'.repeat(64),catalog_hash:'b'.repeat(64),rows:[row()]};
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
beforeEach(()=>{Reader.instances=[];vi.stubGlobal('FileReader',Reader);vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(path)=>path==='/sku-matrix/accounts'?[]:path==='/sku-matrix/inspect'?inspect:path==='/sku-matrix/preview'?preview:{created:0,existing:1,suggested:0,skipped:0,unchanged:false});});
async function file(){fireEvent.change(screen.getByLabelText('Файл XLSX'),{target:{files:[new File(['bytes'],'source.xlsx')]}});await act(async()=>Reader.instances.at(-1)!.finish('AAA'));await screen.findByRole('option',{name:'Товары'});fireEvent.change(screen.getByLabelText('Лист'),{target:{value:'Товары'}});await screen.findByLabelText('Колонка: Артикул');fireEvent.change(screen.getByLabelText('Колонка: Артикул'),{target:{value:'Код'}});}
async function showPreview(){await file();fireEvent.click(screen.getByRole('button',{name:'Предпросмотр'}));await screen.findByText(/Предпросмотр: 1 строк/);}
function decide(){fireEvent.change(screen.getByLabelText('Действие строки 2'),{target:{value:'existing'}});fireEvent.change(screen.getByLabelText('SKU строки 2'),{target:{value:'a'}});fireEvent.change(screen.getByLabelText('Основание строки 2'),{target:{value:'Проверено вручную'}});}
describe('SKU matrix frozen decisions',()=>{
 it('requires explicit candidate and reason and retries identical frozen payload',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>{if(path==='/sku-matrix/accounts')return [];if(path==='/sku-matrix/inspect')return inspect;if(path==='/sku-matrix/preview')return preview;throw new Error('Ответ потерян');});render(<SkuMatrixWorkspace user={user}/>);await showPreview();expect((screen.getByRole('button',{name:'Применить решения'}) as HTMLButtonElement).disabled).toBe(true);decide();fireEvent.click(screen.getByRole('button',{name:'Применить решения'}));await screen.findByText('Ответ потерян');
  const first=vi.mocked(api).mock.calls.find(call=>call[0]==='/sku-matrix/apply')![2];expect(first).toMatchObject({xlsx_base64:'AAA',sheet_name:'Товары',mapping:{code:'Код'},source_sha256:preview.source_sha256,catalog_hash:preview.catalog_hash,selections:[{row:2,mode:'existing',sku_id:'a',sku_version:4,reason:'Проверено вручную'}]});vi.mocked(api).mockResolvedValueOnce({created:0,existing:1,suggested:0,skipped:0,unchanged:true});fireEvent.click(screen.getByRole('button',{name:'Повторить тот же запрос'}));await screen.findByText(/Повтор подтверждён/);expect(vi.mocked(api).mock.calls.filter(call=>call[0]==='/sku-matrix/apply')[1][2]).toBe(first);
 });
 it('invalidates pending preview when mapping changes',async()=>{
  const old=deferred<typeof preview>();vi.mocked(api).mockImplementation(async(path)=>path==='/sku-matrix/accounts'?[]:path==='/sku-matrix/inspect'?inspect:old.promise);render(<SkuMatrixWorkspace user={user}/>);await file();fireEvent.click(screen.getByRole('button',{name:'Предпросмотр'}));fireEvent.change(screen.getByLabelText('Колонка: Артикул'),{target:{value:'Имя'}});await act(async()=>old.resolve(preview));expect(screen.queryByText(/Предпросмотр: 1 строк/)).toBeNull();
 });
 it('ignores old file readers and old-user apply results',async()=>{
  const apply=deferred<object>();const notify=vi.fn(),changed=vi.fn();vi.mocked(api).mockImplementation(async(path)=>path==='/sku-matrix/accounts'?[]:path==='/sku-matrix/inspect'?inspect:path==='/sku-matrix/preview'?preview:apply.promise);const {rerender}=render(<SkuMatrixWorkspace user={user} notify={notify} onChange={changed}/>);fireEvent.change(screen.getByLabelText('Файл XLSX'),{target:{files:[new File(['old'],'old.xlsx')]}});const old=Reader.instances[0];await showPreview();await act(async()=>old.finish('OLD'));expect(vi.mocked(api).mock.calls.some(call=>(call[2] as {xlsx_base64?:string})?.xlsx_base64==='OLD')).toBe(false);decide();fireEvent.click(screen.getByRole('button',{name:'Применить решения'}));rerender(<SkuMatrixWorkspace user={{...user}} notify={notify} onChange={changed}/>);await act(async()=>apply.resolve({created:0,existing:1,suggested:0,skipped:0,unchanged:false}));expect(notify).not.toHaveBeenCalled();expect(changed).not.toHaveBeenCalled();expect(screen.queryByText(/Создано:/)).toBeNull();
 });
 it('clears preview on new file and rejects oversized files before reading',async()=>{
  render(<SkuMatrixWorkspace user={user}/>);await showPreview();fireEvent.change(screen.getByLabelText('Файл XLSX'),{target:{files:[new File(['x'],'next.xlsx')]}});expect(screen.queryByText(/Предпросмотр: 1 строк/)).toBeNull();const large=new File(['x'],'large.xlsx');Object.defineProperty(large,'size',{value:5*1024*1024+1});const count=Reader.instances.length;fireEvent.change(screen.getByLabelText('Файл XLSX'),{target:{files:[large]}});expect(Reader.instances).toHaveLength(count);expect(screen.getByRole('alert').textContent).toContain('5 МиБ');
 });
 it('uses only explicit account and actual header links in the frozen preview',async()=>{
  const account={id:'cabinet-a',system:'wb',name:'Кабинет WB'};
  vi.mocked(api).mockImplementation(async(path)=>path==='/sku-matrix/accounts'?[account]:path==='/sku-matrix/inspect'?inspect:preview);
  render(<SkuMatrixWorkspace user={user}/>);await file();fireEvent.click(screen.getByRole('button',{name:'Добавить колонку связи'}));
  expect((screen.getByRole('button',{name:'Предпросмотр'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Кабинет'),{target:{value:'cabinet-a'}});fireEvent.change(screen.getByLabelText('Колонка внешнего ID'),{target:{value:'Имя'}});fireEvent.click(screen.getByRole('button',{name:'Предпросмотр'}));await screen.findByText(/Предпросмотр: 1 строк/);
  expect(vi.mocked(api).mock.calls.find(call=>call[0]==='/sku-matrix/preview')![2]).toMatchObject({links:[{system:'wb',account_id:'cabinet-a',column:'Имя'}]});
 });
 it('renders at most 25 rows and requires all row decisions',async()=>{
  vi.mocked(api).mockImplementation(async(path)=>path==='/sku-matrix/accounts'?[]:path==='/sku-matrix/inspect'?inspect:{...preview,rows:Array.from({length:30},(_,i)=>row(i+2))});render(<SkuMatrixWorkspace user={user}/>);await file();fireEvent.click(screen.getByRole('button',{name:'Предпросмотр'}));await screen.findByText(/Предпросмотр: 30 строк/);expect(screen.getAllByRole('group')).toHaveLength(25);fireEvent.click(screen.getByRole('button',{name:'Следующие строки'}));expect(screen.getAllByRole('group')).toHaveLength(5);expect((screen.getByRole('button',{name:'Применить решения'}) as HTMLButtonElement).disabled).toBe(true);
 });
 it('records defects only after an explicit click using frozen preview proof and deduplicated replay',async()=>{
  let registration=0;vi.mocked(api).mockImplementation(async(path)=>path==='/sku-matrix/accounts'?[]:path==='/sku-matrix/inspect'?inspect:path==='/sku-matrix/preview'?preview:path==='/import-defects/record-preview'?{created:registration++===0?1:0,existing:registration===1?0:1,record_count:1}:{});
  render(<SkuMatrixWorkspace user={user}/>);await showPreview();expect(vi.mocked(api).mock.calls.some(call=>call[0]==='/import-defects/record-preview')).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'Сохранить замечания в очередь'}));await screen.findByText(/Замечания: создано 1, уже существовали 0/);
  const first=vi.mocked(api).mock.calls.find(call=>call[0]==='/import-defects/record-preview');expect(first).toEqual(['/import-defects/record-preview','POST',{xlsx_base64:'AAA',sheet_name:'Товары',header_row:1,mapping:{code:'Код'},links:[],source_sha256:preview.source_sha256,catalog_hash:preview.catalog_hash,owner_role:'product_manager',assignee_id:null}]);
  fireEvent.click(screen.getByRole('button',{name:'Сохранить замечания в очередь'}));await screen.findByText(/Замечания: создано 0, уже существовали 1/);expect(vi.mocked(api).mock.calls.filter(call=>call[0]==='/import-defects/record-preview')[1]).toEqual(first);
  fireEvent.change(screen.getByLabelText('Колонка: Артикул'),{target:{value:'Имя'}});expect(screen.queryByText(/Замечания: создано/)).toBeNull();
 });
 it('ignores registration results after preview changes or role-session replacement',async()=>{
  const response=deferred<object>();const changed=vi.fn(),notify=vi.fn();vi.mocked(api).mockImplementation(async(path)=>path==='/sku-matrix/accounts'?[]:path==='/sku-matrix/inspect'?inspect:path==='/sku-matrix/preview'?preview:response.promise);
  const view=render(<SkuMatrixWorkspace user={user} onChange={changed} notify={notify}/>);await showPreview();fireEvent.click(screen.getByRole('button',{name:'Сохранить замечания в очередь'}));fireEvent.change(screen.getByLabelText('Колонка: Артикул'),{target:{value:'Имя'}});await act(async()=>response.resolve({created:1,existing:0,record_count:1}));expect(screen.queryByText(/Замечания: создано/)).toBeNull();expect(changed).not.toHaveBeenCalled();expect(notify).not.toHaveBeenCalled();
  const late=deferred<object>();vi.mocked(api).mockImplementation(async(path)=>path==='/sku-matrix/accounts'?[]:path==='/sku-matrix/inspect'?inspect:path==='/sku-matrix/preview'?preview:late.promise);await showPreview();fireEvent.click(screen.getByRole('button',{name:'Сохранить замечания в очередь'}));view.rerender(<SkuMatrixWorkspace user={{...user,roles:['finance']}} onChange={changed} notify={notify}/>);await act(async()=>late.resolve({created:1,existing:0,record_count:1}));expect(screen.queryByText(/Замечания: создано/)).toBeNull();expect(changed).not.toHaveBeenCalled();expect(notify).not.toHaveBeenCalled();
 });
 it('keeps defect registration separate and blocked after an apply attempt',async()=>{
  render(<SkuMatrixWorkspace user={user}/>);await showPreview();decide();fireEvent.click(screen.getByRole('button',{name:'Применить решения'}));await screen.findByText(/Создано: 0; существующих: 1/);expect((screen.getByRole('button',{name:'Сохранить замечания в очередь'}) as HTMLButtonElement).disabled).toBe(true);expect(vi.mocked(api).mock.calls.some(call=>call[0]==='/import-defects/record-preview')).toBe(false);
 });

});
