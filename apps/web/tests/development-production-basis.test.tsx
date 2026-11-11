import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {DevelopmentProductionBasis} from '../features/discovery/DevelopmentProductionBasis';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],permissions:['ideas.write','development.read','suppliers.read','design.read']})}));
const row={id:'dossier-1',version:3,stage:'approval',context_hash:'a'.repeat(64)};
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});return render(<QueryClientProvider client={client}><DevelopmentProductionBasis row={row} done={vi.fn()}/></QueryClientProvider>)}
beforeEach(()=>{vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue({contract:[],packaging:[]})});
it('requires an explicit manual attestation and repeats the original request after a lost response',async()=>{
 vi.mocked(api).mockImplementation(async(_path,method)=>{if(method==='POST')throw Object.assign(new Error('Ответ потерян'),{status:503});return {contract:[],packaging:[]}});
 mount();fireEvent.click(screen.getByRole('button',{name:'Сверить договор'}));const d=screen.getByRole('dialog');
 fireEvent.change(within(d).getByLabelText('Основание'),{target:{value:'manual'}});
 const checkbox=within(d).getByRole('checkbox');expect((checkbox as HTMLInputElement).checked).toBe(false);
 fireEvent.change(within(d).getByLabelText('Документ или ссылка'),{target:{value:'Подписанный договор №42'}});
 fireEvent.change(within(d).getByLabelText('Версия документа'),{target:{value:'2'}});
 fireEvent.change(within(d).getByLabelText('Кем подписан или утверждён'),{target:{value:'Уполномоченный подписант'}});
 fireEvent.change(within(d).getByLabelText('Дата сверки'),{target:{value:'2026-11-01'}});
 fireEvent.change(within(d).getByLabelText('Результат сверки'),{target:{value:'Версия и подпись проверены'}});
 expect((within(d).getByRole('button',{name:'Сохранить основание'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(checkbox);fireEvent.click(within(d).getByRole('button',{name:'Сохранить основание'}));
 await within(d).findByText('Ответ потерян');expect(within(d).getByLabelText('Документ или ссылка').closest('fieldset')?.disabled).toBe(true);
 fireEvent.click(within(d).getByRole('button',{name:'Повторить исходный запрос'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.filter(([,method])=>method==='POST')).toHaveLength(2));
 const calls=vi.mocked(api).mock.calls.filter(([,method])=>method==='POST');expect(calls[0][2]).toEqual(calls[1][2]);
 expect(calls[0][2]).toMatchObject({version:3,mode:'manual',document_version:'2',confirmed:true,context_hash:row.context_hash});
});
it('does not silently select a document and sends the selected registered version',async()=>{
 vi.mocked(api).mockImplementation(async(_path,method)=>method==='POST'?{}:{contract:[{reference_id:'contract-1',reference_version:7,label:'Договор №42'}],packaging:[]});
 mount();fireEvent.click(screen.getByRole('button',{name:'Сверить договор'}));const d=screen.getByRole('dialog');
 const selection=await within(d).findByLabelText('Текущий документ');expect((selection as HTMLSelectElement).value).toBe('');
 fireEvent.change(selection,{target:{value:'contract-1'}});fireEvent.change(within(d).getByLabelText('Результат сверки'),{target:{value:'Подписанный экземпляр проверен'}});
 fireEvent.click(within(d).getByRole('button',{name:'Сохранить основание'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([,method])=>method==='POST')).toBe(true));
 expect(vi.mocked(api).mock.calls.find(([,method])=>method==='POST')?.[2]).toMatchObject({mode:'registered',reference_id:'contract-1',reference_version:7,version:3});
});

it.each([false,true])('recovers a conflict after a lost response=%s only through explicit refresh, preserving the draft',async(lostFirst)=>{
 let writes=0;
 vi.mocked(api).mockImplementation(async(path,method)=>{
  if(method==='POST'){const n=writes++;if(lostFirst&&n===0)throw Object.assign(new Error('Ответ потерян'),{status:503});if(n===(lostFirst?1:0))throw Object.assign(new Error('Основания изменились'),{status:409});return {}}
  if(path==='/v2/development/dossier-1')return {...row,version:8,context_hash:'b'.repeat(64)};
  return {contract:[],packaging:[]};
 });
 mount();fireEvent.click(screen.getByRole('button',{name:'Сверить договор'}));const d=screen.getByRole('dialog');
 fireEvent.change(within(d).getByLabelText('Основание'),{target:{value:'manual'}});
 for(const [label,value] of [['Документ или ссылка','Договор №42'],['Версия документа','2'],['Кем подписан или утверждён','Подписант'],['Дата сверки','2026-11-01'],['Результат сверки','Подпись проверена']])fireEvent.change(within(d).getByLabelText(label),{target:{value}});
 fireEvent.click(within(d).getByRole('checkbox'));fireEvent.click(within(d).getByRole('button',{name:'Сохранить основание'}));
 if(lostFirst){await within(d).findByText('Ответ потерян');fireEvent.click(within(d).getByRole('button',{name:'Повторить исходный запрос'}))}
 await within(d).findByText('Основания изменились');
 expect((within(d).getByRole('button',{name:'Сохранить основание'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(within(d).getByRole('button',{name:'Обновить основания, сохранив поля'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path==='/v2/development/dossier-1')).toBe(true));
 await waitFor(()=>expect((within(d).getByRole('checkbox') as HTMLInputElement).checked).toBe(false));
 expect((within(d).getByLabelText('Документ или ссылка') as HTMLInputElement).value).toBe('Договор №42');
 expect((within(d).getByLabelText('Результат сверки') as HTMLTextAreaElement).value).toBe('Подпись проверена');
 fireEvent.click(within(d).getByRole('checkbox'));fireEvent.click(within(d).getByRole('button',{name:'Сохранить основание'}));
 await waitFor(()=>expect(writes).toBe(lostFirst?3:2));
 const calls=vi.mocked(api).mock.calls.filter(([,method])=>method==='POST');
 expect(calls[0][2]).toMatchObject({version:3,context_hash:row.context_hash});
 expect(calls.at(-1)?.[2]).toMatchObject({version:8,context_hash:'b'.repeat(64),document_ref:'Договор №42',confirmed:true});
 expect((calls[0][2] as {request_key:string}).request_key).not.toBe((calls.at(-1)?.[2] as {request_key:string}).request_key);
});

it('keeps a historical launch visible and flags unverified grounds without reopening it',()=>{
 const client=new QueryClient();render(<QueryClientProvider client={client}><DevelopmentProductionBasis row={{...row,stage:'launched'}} done={vi.fn()}/></QueryClientProvider>);
 expect(screen.getByRole('status').textContent).toContain('Запуск зарегистрирован ранее');
 expect(screen.queryByRole('button',{name:'Сверить договор'})).toBeNull();
 expect(screen.queryByRole('button',{name:'Сверить упаковку'})).toBeNull();
 expect(vi.mocked(api)).not.toHaveBeenCalled();
});
