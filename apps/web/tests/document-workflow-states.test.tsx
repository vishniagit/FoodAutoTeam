import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {QualityDocs} from '../features/products/QualityDocs';
import {api} from '../lib/api';
const role=vi.hoisted(()=>({permissions:['catalog.read','catalog.write','compliance.read','automation.write']}));
vi.mock('next/navigation',()=>({usePathname:()=>'/products/documents',useSearchParams:()=>new URLSearchParams()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({...role,roles:['head'],role_names:{}})}));
vi.mock('../features/products/ProductGuide',()=>({ProductGuide:()=>null}));

vi.mock('../lib/api',()=>({api:vi.fn()}));
const products=[{id:'a',sku_id:'a',name:'Товар А',code:'A-01',state:'missing',documents:[],version:1,status:'active'},{id:'b',sku_id:'b',name:'Товар Б',code:'B-02',state:'missing',documents:[],version:1,status:'active'}];
const data={items:products,summary:{missing:2,expired:0,soon:0,valid:0},kinds:{declaration:'Декларация'},today:'2026-10-18',soon_days:30,can:{write:true}};
const policy={enabled:false,routes:{},allowed_roles:[],version:2};
function fallback(path:string){if(path==='/quality-expiry/policy')return policy;if(path.startsWith('/catalog-page'))return {items:products,has_more:false,next_cursor:null};if(path.startsWith('/catalog-options/'))return products.find(p=>path.endsWith('/'+p.id));return data}
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><QualityDocs/></QueryClientProvider>)}
beforeEach(()=>{role.permissions=['catalog.read','catalog.write','compliance.read','automation.write'];vi.mocked(api).mockReset();vi.mocked(api).mockImplementation(async(path)=>fallback(path));vi.spyOn(window,'confirm').mockReturnValue(false).mockClear()});
it('does not mistake missing policy permission for disabled reminders',async()=>{role.permissions=['catalog.read'];mount();await screen.findByText('Правила напоминаний доступны сотрудникам с правом чтения документов качества.');expect(vi.mocked(api).mock.calls.some(([p])=>p==='/quality-expiry/policy')).toBe(false);expect(screen.queryByText('Напоминания выключены: задачи о сроках документов не ставятся.')).toBeNull()});
it('shows loading and retry for policy failure without hiding loaded documents',async()=>{
 let fail!:(reason:Error)=>void;vi.mocked(api).mockImplementation(async(path)=>path==='/quality-expiry/policy'?new Promise((_,reject)=>{fail=reject}):fallback(path));mount();await screen.findByText('Загружаем правила напоминаний…');await act(async()=>fail(new Error('Правила временно недоступны')));await screen.findByText('Правила временно недоступны');expect(screen.getByRole('link',{name:'Товар А'})).toBeTruthy();vi.mocked(api).mockImplementation(async(path)=>fallback(path));fireEvent.click(screen.getByRole('button',{name:'Повторить'}));await screen.findByText(/Напоминания выключены/);
});
it('requires an explicit product and clears metadata and file on an accepted product change',async()=>{
 mount();fireEvent.click(await screen.findByRole('button',{name:'Добавить документ'}));const d=screen.getByRole('dialog'),field=within(d).getByRole('region',{name:'Товар документа'});expect(within(d).getByRole('button',{name:'Сохранить документ'})).toHaveProperty('disabled',true);fireEvent.click(within(field).getByRole('button',{name:'Выбрать товар'}));fireEvent.click(await within(field).findByRole('button',{name:'Выбрать A-01 · Товар А'}));fireEvent.change(within(d).getByLabelText('Номер'),{target:{value:'DOC-A'}});fireEvent.change(within(d).getByLabelText('Загрузить файл · PDF, PNG, JPEG до 20 МБ'),{target:{files:[new File(['%PDF-1.4'],'proof.pdf',{type:'application/pdf'})]}});await within(d).findByText('proof.pdf');
 fireEvent.click(within(field).getByRole('button',{name:'Изменить товар'}));fireEvent.click(await within(field).findByRole('button',{name:'Выбрать B-02 · Товар Б'}));expect(window.confirm).toHaveBeenCalled();expect(within(d).getByLabelText('Номер')).toHaveProperty('value','DOC-A');expect(within(d).getByText('proof.pdf')).toBeTruthy();vi.mocked(window.confirm).mockReturnValueOnce(true);fireEvent.click(within(field).getByRole('button',{name:'Изменить товар'}));fireEvent.click(await within(field).findByRole('button',{name:'Выбрать B-02 · Товар Б'}));await waitFor(()=>expect(within(d).getByLabelText('Номер')).toHaveProperty('value',''));expect(within(d).queryByText('proof.pdf')).toBeNull();expect(within(d).getByLabelText('Или ссылка на файл')).toHaveProperty('value','');expect(within(field).getByText('Товар Б')).toBeTruthy();expect(vi.mocked(api).mock.calls.some(([,m])=>m&&m!=='GET')).toBe(false);
});
