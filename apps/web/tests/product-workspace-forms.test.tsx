import {beforeEach,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ContentWorkspace} from '../features/products/ContentWorkspace';
import {QualityDocs} from '../features/products/QualityDocs';
import {Ideas} from '../features/products/Ideas';
import {api} from '../lib/api';
const session=vi.hoisted(()=>({roles:['head'],permissions:['content.read','content.write','catalog.read','compliance.read','compliance.write']}));
vi.mock('next/navigation',()=>({usePathname:()=>'/products/content',useSearchParams:()=>new URLSearchParams()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../features/photo-editor/CatalogChooser',()=>({CatalogChooser:({onChoose}:{onChoose:(s:{id:string;name:string})=>void})=><button onClick={()=>onChoose({id:'sku',name:'Новый товар'})}>Выбрать тестовый товар</button>}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const card={id:'card',sku_id:'sku',channel:'Ozon',title:'Контент нового товара',description:'Описание товара для покупателя',facts:{},status:'draft',version:3};
function mount(ui:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});return {...render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>),client};}
beforeEach(()=>{vi.mocked(api).mockReset();});
it('edits an internal content draft and sends the current version',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>{if(path==='/content-cards')return [card];if(path.includes('/workflow'))return {items:[]};if(path.includes('/attachments/'))return {attachments:[]};if(path.includes('/content-quality/'))return {issues:[],ready:true};if(method==='PUT')return {version:4,status:'draft'};return {};});
 const view=mount(<ContentWorkspace/>);view.client.setQueryData(['readiness'],{ready:0});fireEvent.click(await screen.findByRole('button',{name:'Открыть'}));
 const title=await screen.findByLabelText('Название');fireEvent.change(title,{target:{value:'Исправленное название товара'}});
 fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик'}));
 await waitFor(()=>expect(api).toHaveBeenCalledWith('/content-cards/card','PUT',expect.objectContaining({version:3,title:'Исправленное название товара',sku_id:'sku',channel:'Ozon'})));
 await waitFor(()=>expect(view.client.getQueryState(['readiness'])?.isInvalidated).toBe(true));
});
it('creates a card for the explicitly selected marketplace',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>{if(path==='/content-cards'&&method==='POST')return {id:'created',version:1};if(path==='/content-cards')return [];if(path.includes('attachments'))return {attachments:[]};if(path.includes('workflow'))return {items:[]};return {issues:[]};});
 mount(<ContentWorkspace/>);await screen.findByText('Карточек пока нет');fireEvent.click(screen.getByRole('button',{name:'Площадка новой карточки'}));fireEvent.click(screen.getByRole('menuitem',{name:'Ozon'}));fireEvent.click(screen.getByRole('button',{name:'Создать карточку'}));fireEvent.click(screen.getByRole('button',{name:'Выбрать тестовый товар'}));expect(vi.mocked(api).mock.calls.some(([,method])=>method==='POST')).toBe(false);fireEvent.change(screen.getByLabelText('Описание'),{target:{value:'Подготовленное описание нового товара'}});fireEvent.click(screen.getByRole('button',{name:'Создать черновик'}));
 await waitFor(()=>expect(api).toHaveBeenCalledWith('/content-cards','POST',expect.objectContaining({sku_id:'sku',channel:'Ozon'})));
 await screen.findByRole('dialog',{name:'Материалы товара'});
});
it('creates an idea directly from the ideas registry',async()=>{
 vi.mocked(api).mockImplementation(async(path)=>path==='/v2/products/ideas'?{items:[],factors:[],can:{edit:true,decide:true}}:{});
 mount(<Ideas/>);fireEvent.click(await screen.findByRole('button',{name:'Добавить идею'}));
 fireEvent.change(screen.getByLabelText('Название'),{target:{value:'Идея нового продукта'}});fireEvent.change(screen.getByLabelText('Концепция'),{target:{value:'Понятная концепция нового продукта'}});fireEvent.change(screen.getByLabelText('Ожидаемая цена продажи, ₽'),{target:{value:'200,50'}});fireEvent.change(screen.getByLabelText('Ожидаемая себестоимость, ₽'),{target:{value:'80,00'}});fireEvent.click(screen.getByRole('button',{name:'Создать идею'}));
 await waitFor(()=>expect(api).toHaveBeenCalledWith('/ideas','POST',expect.objectContaining({title:'Идея нового продукта',price:'200.50',cost:'80.00',request_id:expect.any(String)})));
});
it('uploads a document file together with its metadata',async()=>{
 vi.mocked(api).mockImplementation(async(path)=>path==='/v2/products/documents'?{items:[{sku_id:'sku',name:'Новый товар',code:'SKU',state:'missing',documents:[]}],summary:{missing:1,expired:0,soon:0,valid:0},kinds:{declaration:'Декларация'},today:'2026-10-16',soon_days:60,can:{write:true}}:path==='/quality-expiry/policy'?{enabled:false,routes:{},allowed_roles:[],version:1}:{});
 mount(<QualityDocs sku="sku"/>);fireEvent.click(await screen.findByRole('button',{name:'Добавить документ'}));fireEvent.change(screen.getByLabelText('Номер'),{target:{value:'DECL-2026'}});
 const file=new File(['%PDF-1.4'],'document.pdf',{type:'application/pdf'});fireEvent.change(screen.getByLabelText('Загрузить файл · PDF, PNG, JPEG до 20 МБ'),{target:{files:[file]}});
 await screen.findByText('document.pdf');fireEvent.click(screen.getByRole('button',{name:'Сохранить документ'}));
 await waitFor(()=>expect(api).toHaveBeenCalledWith('/product-documents','POST',expect.objectContaining({sku_id:'sku',number:'DECL-2026',file:expect.objectContaining({file_name:'document.pdf',mime_type:'application/pdf',content_base64:expect.any(String)})})));
});
it('keeps the editing version when another user updates the list',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>{if(path==='/content-cards')return [card];if(path.includes('/workflow'))return {items:[]};if(path.includes('/attachments/'))return {attachments:[]};if(path.includes('/content-quality/'))return {issues:[],ready:true};if(method==='PUT')throw new Error('Карточка изменилась');return {};});
 const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});render(<QueryClientProvider client={client}><ContentWorkspace/></QueryClientProvider>);
 fireEvent.click(await screen.findByRole('button',{name:'Открыть'}));const title=await screen.findByLabelText('Название');fireEvent.change(title,{target:{value:'Мой несохранённый текст'}});
 client.setQueryData(['content-drafts'],[{...card,version:4,title:'Правка другого сотрудника'}]);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик'}));await screen.findByText('Карточка изменилась');
 expect(api).toHaveBeenCalledWith('/content-cards/card','PUT',expect.objectContaining({version:3,title:'Мой несохранённый текст'}));expect((title as HTMLInputElement).value).toBe('Мой несохранённый текст');
});
