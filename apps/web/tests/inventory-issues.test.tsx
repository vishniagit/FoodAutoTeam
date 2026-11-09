import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {InventoryIssues} from '../features/supply/InventoryIssues';
import {api} from '../lib/api';

const session=vi.hoisted(()=>({id:'operator',tenant_id:'demo',roles:['logistician'],permissions:['procurement.read','procurement.write','catalog.read']}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/navigation',()=>({usePathname:()=>'/supply/issues',useSearchParams:()=>new URLSearchParams()}));
const product={id:'sku',name:'Гранола',code:'GR-1',status:'active',version:3};
const allocation={receipt_id:'receipt',lot:'Партия FEFO',quantity:2,expires_on:'2027-01-01'};
const plan={available:true,shortage:0,stock:12,policy:'FEFO: годные партии вне карантина',allocations:[allocation]};
const row={id:'issue',reference:'ОТП-1',sku_id:'sku',sku_name:'Гранола',sku_code:'GR-1',quantity:2,created_at:'2026-11-04T10:00:00Z'};
const page=(items:typeof row[]=[])=>({items,has_more:false,next_cursor:null,as_of:'2026-11-04T10:00:00Z'});
function defaults(path:string,method?:string){
 if(path.startsWith('/inventory/issues-page'))return page();
 if(path.startsWith('/catalog-page'))return {items:[product],has_more:false,next_cursor:null};
 if(path==='/catalog-options/sku')return product;
 if(path.startsWith('/inventory/plan?'))return plan;
 if(path==='/inventory/issues'&&method==='POST')return {id:'issue',allocations:[allocation],unchanged:false};
 if(path==='/procurement-read/issues/issue')return {...row,purpose:'Передача по накладной',allocations:[allocation]};
 throw new Error(path);
}
function mount(props:{sku?:string;reference?:string}={}){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><InventoryIssues {...props}/></QueryClientProvider>)}
async function fill(){
 fireEvent.click(await screen.findByRole('button',{name:'Новый отпуск'}));
 const dialog=screen.getByRole('dialog',{name:'Новый отпуск со склада'});
 fireEvent.click(within(dialog).getByRole('button',{name:'Выбрать товар'}));
 fireEvent.click(await within(dialog).findByRole('button',{name:'Выбрать GR-1 · Гранола'}));
 fireEvent.change(within(dialog).getByLabelText('Количество, единиц каталога'),{target:{value:'2'}});
 fireEvent.change(within(dialog).getByLabelText('Основание отпуска'),{target:{value:'Передача по накладной'}});
 await waitFor(()=>expect(within(dialog).getByRole('button',{name:'Подобрать партии FEFO'}).matches(':disabled')).toBe(false));
 fireEvent.click(within(dialog).getByRole('button',{name:'Подобрать партии FEFO'}));
 await within(dialog).findByRole('region',{name:'Расчёт FEFO'});
 return dialog;
}
const posts=()=>vi.mocked(api).mock.calls.filter(([path,method])=>path==='/inventory/issues'&&method==='POST');
beforeEach(()=>{
 session.permissions=['procurement.read','procurement.write','catalog.read'];
 vi.mocked(api).mockReset().mockImplementation(async(path,method)=>defaults(path,method) as never);
 vi.spyOn(window,'confirm').mockReturnValue(false);
});

it('does not request private records without procurement read access',()=>{
 session.permissions=['catalog.read'];mount();expect(screen.getByText('Нет доступа к отпуску со склада')).toBeTruthy();expect(api).not.toHaveBeenCalled();
});

it('lets a reader inspect the journal and source lots without creating an issue',async()=>{
 session.permissions=['procurement.read'];vi.mocked(api).mockImplementation(async(path,method)=>path.startsWith('/inventory/issues-page')?page([row]) as never:defaults(path,method) as never);
 mount();fireEvent.click(await screen.findByRole('button',{name:'Партии и основание'}));await screen.findByText('Основание: Передача по накладной');expect(screen.getByText('Партия FEFO')).toBeTruthy();expect(screen.queryByRole('button',{name:'Новый отпуск'})).toBeNull();expect(posts()).toHaveLength(0);
});

it('requires FEFO and explicit physical confirmation, then prevents competing submits',async()=>{
 let finish:(value:unknown)=>void=()=>{};
 vi.mocked(api).mockImplementation(async(path,method)=>path==='/inventory/issues'&&method==='POST'?await new Promise<unknown>(resolve=>{finish=resolve}) as never:defaults(path,method) as never);
 mount();const dialog=await fill(),submit=within(dialog).getByRole('button',{name:'Провести отпуск со склада'});
 expect(submit.matches(':disabled')).toBe(true);expect(posts()).toHaveLength(0);
 fireEvent.click(within(dialog).getByRole('checkbox',{name:/Подтверждаю фактическую передачу 2 шт/}));
 fireEvent.submit(submit.closest('form')!);fireEvent.submit(submit.closest('form')!);
 await waitFor(()=>expect(posts()).toHaveLength(1));expect(posts()[0][2]).toMatchObject({sku_id:'sku',quantity:2,purpose:'Передача по накладной'});
 finish({id:'issue',allocations:[allocation],unchanged:false});await screen.findByText(/Отпуск ОТП-.* проведён/);
});

it('does not allow an issue when FEFO cannot establish usable quantity',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path.startsWith('/inventory/plan?')?{...plan,available:false,shortage:1} as never:defaults(path,method) as never);
 mount();const dialog=await fill();expect(within(dialog).getByText('Недостаточно годного запаса')).toBeTruthy();expect(within(dialog).queryByRole('checkbox')).toBeNull();expect(within(dialog).getByRole('button',{name:'Провести отпуск со склада'}).matches(':disabled')).toBe(true);expect(posts()).toHaveLength(0);
});

it('keeps the original number and body after an unknown response and closing the dialog',async()=>{
 let attempts=0;
 vi.mocked(api).mockImplementation(async(path,method)=>{if(path==='/inventory/issues'&&method==='POST'&&++attempts===1)throw Object.assign(new Error('Ответ не подтверждён'),{status:503});return defaults(path,method) as never});
 mount();let dialog=await fill();const reference=(within(dialog).getByLabelText('Номер операции') as HTMLInputElement).value;
 fireEvent.click(within(dialog).getByRole('checkbox'));fireEvent.click(within(dialog).getByRole('button',{name:'Провести отпуск со склада'}));await within(dialog).findByText('Ответ не подтверждён');
 expect(within(dialog).getByLabelText('Количество, единиц каталога').matches(':disabled')).toBe(true);
 fireEvent.click(within(dialog).getByRole('button',{name:'Закрыть'}));expect(screen.getByRole('dialog')).toBeTruthy();
 vi.mocked(window.confirm).mockReturnValue(true);fireEvent.click(within(dialog).getByRole('button',{name:'Закрыть'}));
 const unload=new Event('beforeunload',{cancelable:true});window.dispatchEvent(unload);expect(unload.defaultPrevented).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Продолжить отпуск'}));dialog=screen.getByRole('dialog');expect(within(dialog).getByLabelText('Номер операции')).toHaveProperty('value',reference);
 fireEvent.click(within(dialog).getByRole('checkbox'));fireEvent.click(within(dialog).getByRole('button',{name:'Проверить и повторить тот же отпуск'}));await screen.findByText(/Отпуск ОТП-.* проведён/);expect(posts()).toHaveLength(2);expect(posts()[1][2]).toEqual(posts()[0][2]);
});

it('requires a new FEFO check after a definite stock validation rejection',async()=>{
 let attempts=0;vi.mocked(api).mockImplementation(async(path,method)=>{if(path==='/inventory/issues'&&method==='POST'&&++attempts===1)throw Object.assign(new Error('Недостаточно годного запаса'),{status:422});return defaults(path,method) as never});
 mount();const dialog=await fill();fireEvent.click(within(dialog).getByRole('checkbox'));fireEvent.click(within(dialog).getByRole('button',{name:'Провести отпуск со склада'}));await within(dialog).findByText('Недостаточно годного запаса');
 expect(within(dialog).getByLabelText('Количество, единиц каталога').matches(':disabled')).toBe(false);expect(within(dialog).queryByRole('region',{name:'Расчёт FEFO'})).toBeNull();expect(within(dialog).getByRole('button',{name:'Провести отпуск со склада'}).matches(':disabled')).toBe(true);
});

it('uses bounded server search, a product filter and cursor pagination',async()=>{
 vi.mocked(api).mockImplementation(async(path,method)=>path.startsWith('/inventory/issues-page')?{...page([row]),has_more:true,next_cursor:'cursor-2'} as never:defaults(path,method) as never);
 mount({sku:'sku',reference:'ОТП-1'});await screen.findByText('ОТП-1');
 expect(vi.mocked(api).mock.calls.some(([path])=>path.includes('limit=25')&&path.includes('sku_id=sku')&&decodeURIComponent(path).includes('q=ОТП-1'))).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Следующая страница'}));await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.includes('cursor=cursor-2'))).toBe(true));
 fireEvent.change(screen.getByLabelText('Поиск отпуска'),{target:{value:'GR-1'}});fireEvent.click(screen.getByRole('button',{name:'Найти'}));await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.includes('q=GR-1')&&!path.includes('cursor='))).toBe(true));
});

it('invalidates the plan and physical confirmation when quantity changes',async()=>{
 mount();const dialog=await fill();fireEvent.click(within(dialog).getByRole('checkbox'));fireEvent.change(within(dialog).getByLabelText('Количество, единиц каталога'),{target:{value:'3'}});
 expect(within(dialog).queryByRole('region',{name:'Расчёт FEFO'})).toBeNull();expect(within(dialog).getByRole('button',{name:'Провести отпуск со склада'}).matches(':disabled')).toBe(true);expect(posts()).toHaveLength(0);
});
