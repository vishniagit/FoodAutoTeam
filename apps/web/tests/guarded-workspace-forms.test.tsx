import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Specs} from '../features/products/Specs';
import {Attributes} from '../features/products/Attributes';
import {QualityDocs} from '../features/products/QualityDocs';
import {Samples} from '../features/products/Samples';
import {Templates} from '../features/tasks/Templates';
import {PayoutRegister} from '../features/finance/PayoutRegister';
import {api} from '../lib/api';
const push=vi.hoisted(()=>vi.fn());
vi.mock('next/navigation',()=>({usePathname:()=>'/products/specs',useSearchParams:()=>new URLSearchParams(),useRouter:()=>({push})}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],permissions:['catalog.read','catalog.write','compliance.read','compliance.write','tasks.write','finance.write','automation.write'],role_names:{head:'Руководитель'}})}));

vi.mock('../features/products/ProductScope',()=>({ProductScope:()=>null}));
vi.mock('../features/products/ProductGuide',()=>({ProductGuide:()=>null}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const product={sku_id:'sku-a',name:'Гранола с орехами',code:'TEST-A',category:'Завтраки'};
const spec={...product,version:3,state:'empty',ingredients:null,allergens:null,energy_kcal:null,protein_g:null,fat_g:null,carbs_g:null,net_weight_g:null,shelf_life_days:null,storage:null,manufacturer_name:null,manufacturer_address:null,source_note:null,facts_confirmed:false,missing:[],missing_names:[],energy_gap:null};
function mount(child:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});render(<QueryClientProvider client={client}>{child}</QueryClientProvider>);return client}
const writes=()=>vi.mocked(api).mock.calls.filter(c=>c[1]&&c[1]!=='GET');
beforeEach(()=>{vi.mocked(api).mockReset();push.mockReset();vi.spyOn(window,'confirm').mockReturnValue(false)});
it('retains the observed food version and dirty text across a conflicting save and background refetch',async()=>{
 const data={items:[spec],summary:{empty:1,partial:0,unconfirmed:0,complete:0},allergens:[],can:{write:true}};
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PUT')throw Object.assign(new Error('Конфликт версии'),{status:409});return data});
 const client=mount(<Specs/>);fireEvent.click(await screen.findByRole('button',{name:'Заполнить'}));fireEvent.change(screen.getByLabelText('Состав'),{target:{value:'Мои новые ингредиенты'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик'}));await screen.findByText('Конфликт версии');
 await act(async()=>{client.setQueryData(['specs'],{...data,items:[{...spec,version:4,ingredients:'Чужие изменения'}]})});fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(screen.getByLabelText('Состав')).toHaveProperty('value','Мои новые ингредиенты');fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик'}));await waitFor(()=>expect(writes()).toHaveLength(2));expect(writes().every(c=>(c[2] as {version:number}).version===3)).toBe(true);
});
it('changes attribute request identity only when its complete submitted value or provenance changes',async()=>{
 const data={items:[{...product,sku_version:7,state:'empty',filled:0,stale:[],values:{}}],summary:{empty:1,filled:0,stale:0},keys:[{key:'pack',label:'Штук в комплекте',type:'integer',owner_role:'buyer',min:1,max:100,may_write:true}],sources:[{code:'manual',label:'Вручную'}]};
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PUT')throw new Error('Ответ потерян');return data});mount(<Attributes/>);fireEvent.click(await screen.findByRole('button',{name:'Заполнить'}));fireEvent.change(screen.getByLabelText('Штук в комплекте'),{target:{value:'10'}});fireEvent.change(screen.getByLabelText('Документ или основание'),{target:{value:'Письмо поставщика'}});
 const save=()=>fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));save();await screen.findByText('Ответ потерян');save();await waitFor(()=>expect(writes()).toHaveLength(2));await waitFor(()=>expect(screen.getByRole('button',{name:'Сохранить'})).toHaveProperty('disabled',false));fireEvent.change(screen.getByLabelText('Штук в комплекте'),{target:{value:'12'}});save();await waitFor(()=>expect(writes()).toHaveLength(3));
 const items=writes().map(c=>(c[2] as {items:Record<string,unknown>[]}).items[0]);expect(items[0].idempotency_key).toBe(items[1].idempotency_key);expect(items[2].idempotency_key).not.toBe(items[0].idempotency_key);expect(items.every(x=>x.sku_version===7&&x.version===0)).toBe(true);
});
it('retries a quality document with the same request id and changes it for corrected metadata',async()=>{
 const data={items:[{...product,state:'missing',state_name:'Нет документа',until:null,days_left:null,documents:[]}],summary:{missing:1,expired:0,soon:0,valid:0,future:0},kinds:{declaration:'Декларация'},today:'2026-10-18',soon_days:30,can:{write:true}};
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='POST')throw Object.assign(new Error('Ответ потерян'),{status:503});return path==='/quality-expiry/policy'?{enabled:false,routes:{},allowed_roles:[],version:1}:data});mount(<QualityDocs sku="sku-a"/>);fireEvent.click(await screen.findByRole('button',{name:'Добавить документ'}));fireEvent.change(screen.getByLabelText('Номер'),{target:{value:'DECL-01'}});fireEvent.change(screen.getByLabelText('Или ссылка на файл'),{target:{value:'https://example.test/doc.pdf'}});
 const save=()=>fireEvent.click(screen.getByRole('button',{name:'Сохранить документ'}));save();await screen.findByText('Ответ потерян');save();await waitFor(()=>expect(writes()).toHaveLength(2));await waitFor(()=>expect(screen.getByRole('button',{name:'Сохранить документ'})).toHaveProperty('disabled',false));fireEvent.change(screen.getByLabelText('Номер'),{target:{value:'DECL-02'}});save();await waitFor(()=>expect(writes()).toHaveLength(3));const bodies=writes().map(c=>c[2] as Record<string,unknown>);expect(bodies[0].request_id).toBe(bodies[1].request_id);expect(bodies[2].request_id).not.toBe(bodies[0].request_id);
});
it('protects a quality document while its file is being read, then keeps the uploaded draft',async()=>{
 let finishReading:(()=>void)|undefined;
 const Original=globalThis.FileReader;
 class SlowReader{result:string|null=null;onload:(()=>void)|null=null;onerror:(()=>void)|null=null;readAsDataURL(){finishReading=()=>{this.result='data:application/pdf;base64,cGRm';this.onload?.()}}}
 globalThis.FileReader=SlowReader as unknown as typeof FileReader;
 try{
  vi.mocked(api).mockImplementation(async path=>path==='/quality-expiry/policy'?{enabled:false,routes:{},allowed_roles:[],version:1}:{items:[{...product,state:'missing',state_name:'Нет документа',until:null,days_left:null,documents:[]}],summary:{missing:1,expired:0,soon:0,valid:0},kinds:{declaration:'Декларация'},today:'2026-10-18',soon_days:30,can:{write:true}});
  mount(<QualityDocs sku="sku-a"/>);fireEvent.click(await screen.findByRole('button',{name:'Добавить документ'}));fireEvent.change(screen.getByLabelText('Загрузить файл · PDF, PNG, JPEG до 20 МБ'),{target:{files:[new File(['pdf'],'proof.pdf',{type:'application/pdf'})]}});await screen.findByText('Читаем файл…');expect((screen.getByLabelText('Номер').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(screen.getByRole('dialog')).toBeTruthy();expect(window.confirm).not.toHaveBeenCalled();await act(async()=>{finishReading!()});await screen.findByText('proof.pdf');fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(screen.getByText('proof.pdf')).toBeTruthy();expect(window.confirm).toHaveBeenCalled();expect(writes()).toHaveLength(0);
 }finally{globalThis.FileReader=Original}
});
it('does not silently replace the reminder version when its policy refetches during editing',async()=>{
 const policy={enabled:false,routes:{'60':'head','30':'head','7':'head','0':'head'},allowed_roles:['head'],version:2};
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='PUT')throw Object.assign(new Error('Конфликт политики'),{status:409});return path==='/quality-expiry/policy'?policy:{items:[],summary:{missing:0,expired:0,soon:0,valid:0},kinds:{},today:'2026-10-18',soon_days:30,can:{write:true}}});
 const client=mount(<QualityDocs/>);fireEvent.click(await screen.findByRole('button',{name:'Настроить'}));fireEvent.click(screen.getByRole('checkbox',{name:'Ставить задачи о сроках документов'}));await act(async()=>{client.setQueryData(['quality-expiry-policy'],{...policy,version:3})});fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findByText('Конфликт политики');expect(writes()[0][2]).toMatchObject({version:2,enabled:true});expect(screen.getByRole('checkbox',{name:'Ставить задачи о сроках документов'})).toHaveProperty('checked',true);
});
it('retries a sample request without a second logical sample and keeps edits after a cancelled close',async()=>{
 const data={items:[],products:[{id:'sku-a',name:product.name,code:product.code}],suppliers:[{id:'supplier-a',name:'Поставщик'}],product:null,can:{request:true,decide:true}};
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='POST')throw new Error('Ответ потерян');if(path.startsWith('/catalog-page'))return {items:[{...product,id:product.sku_id,status:'active'}],has_more:false,next_cursor:null};if(path.startsWith('/catalog-options/'))return {...product,id:product.sku_id,status:'active'};return data});mount(<Samples/>);fireEvent.click(await screen.findByRole('button',{name:'Запросить образец'}));const field=screen.getByRole('region',{name:'Товар образца'});fireEvent.click(within(field).getByRole('button',{name:'Выбрать товар'}));fireEvent.click(await within(field).findByRole('button',{name:'Выбрать '+product.code+' · '+product.name}));fireEvent.change(screen.getByLabelText('Поставщик'),{target:{value:'supplier-a'}});await waitFor(()=>expect(screen.getByRole('button',{name:'Запросить'}).matches(':disabled')).toBe(false));fireEvent.change(screen.getByLabelText('Комментарий для закупщика'),{target:{value:'Важные условия'}});fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(screen.getByLabelText('Комментарий для закупщика')).toHaveProperty('value','Важные условия');
 fireEvent.click(screen.getByRole('button',{name:'Запросить'}));await screen.findByText('Ответ потерян');fireEvent.click(screen.getByRole('button',{name:'Повторить запрос образца'}));await waitFor(()=>expect(writes()).toHaveLength(2));expect((writes()[0][2] as {request_key:string}).request_key).toBe((writes()[1][2] as {request_key:string}).request_key);
});
it('blocks repeating a template create whose response was lost and keeps the draft visible',async()=>{
 const template={code:'fixture',title:'Сверить остатки',role:'head',calendar_sla_minutes:1440,checklist:[],autoclose_criterion:'Сверка завершена',automatic_resolution_supported:false};
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='POST')throw new Error('Ответ потерян');return {rows:[template]}});mount(<Templates/>);fireEvent.click(await screen.findByRole('button',{name:/^Поставить задачу/}));const d=screen.getByRole('dialog');fireEvent.change(within(d).getByLabelText('Название'),{target:{value:'Проверить склад гранолы'}});fireEvent.click(within(d).getByRole('button',{name:'Поставить'}));await screen.findByText(/Повторная отправка остановлена/);fireEvent.submit(within(d).getByLabelText('Название').closest('form')!);expect(writes()).toHaveLength(1);expect(push).not.toHaveBeenCalled();expect(within(d).getByLabelText('Название')).toHaveProperty('value','Проверить склад гранолы');
});
it('uses the same payout identity for a retry but a separate identity for a different reconciliation decision',async()=>{
 const payout={key:'p',provider:'ozon',channel:'Ozon',since:'2026-10-01',until:'2026-10-15',amount:'100',report_amount:'100',complete:true,without:[],received:'0',difference:'0',state:'waiting',state_name:'Ждём',task:false,receipts:[]};
 vi.mocked(api).mockImplementation(async(path,method)=>{if(method==='POST')throw new Error('Ответ потерян');return {items:[payout],summary:{waiting:1,mismatch:0,expected_open:'100'},banks:['Тестовый счёт'],today:'2026-10-18',can:{write:true}}});mount(<PayoutRegister/>);fireEvent.click(await screen.findByRole('button',{name:'Пришли деньги'}));fireEvent.change(screen.getByLabelText('Сумма на счёт, ₽'),{target:{value:'90'}});fireEvent.change(screen.getByLabelText('Номер платёжки'),{target:{value:'ПП-123'}});
 fireEvent.click(screen.getByRole('button',{name:'Принять разницу'}));await screen.findByText('Ответ потерян');fireEvent.click(screen.getByRole('button',{name:'Принять разницу'}));await waitFor(()=>expect(writes()).toHaveLength(2));await waitFor(()=>expect(screen.getByRole('button',{name:'Принять разницу'})).toHaveProperty('disabled',false));fireEvent.click(screen.getByRole('button',{name:'Расхождение — разобраться'}));await waitFor(()=>expect(writes()).toHaveLength(3));const bodies=writes().map(c=>c[2] as Record<string,unknown>);expect(bodies[0].idempotency_key).toBe(bodies[1].idempotency_key);expect(bodies[2].idempotency_key).not.toBe(bodies[0].idempotency_key);expect(bodies.map(b=>b.decision)).toEqual(['accept','accept','mismatch']);
});
