import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {PackagingStudio} from '../features/packaging/PackagingStudio';
import {comparisonImages,packagingPayload,defaultPackaging,referenceError} from '../features/packaging/packagingStudio';
import {api} from '../lib/api';
import {packagingDraftKey} from '../features/packaging/packagingDraft';
import type {User} from '../lib/types';
const session=vi.hoisted(()=>({user:{roles:['designer'],permissions:['design.read','design.write'],role_names:{},demo:true} as User}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>session.user}));
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(window.location.search),usePathname:()=>'/products/design'}));
vi.mock('../features/products/ProductScope',()=>({ProductScope:({sku,name}:{sku:string;name:string})=><div data-ui="product-scope" data-sku={sku}>{name}</div>}));
vi.mock('../components/CatalogProductPicker',()=>({CatalogProductPicker:({onChange}:{onChange:(value:unknown)=>void})=><button onClick={()=>onChange({id:'sku-a',name:'Гранола',code:'SKU-A',version:7,status:'active'})}>Выбрать товар А</button>}));
vi.mock('../features/packaging/packagingStudio',async importOriginal=>({...await importOriginal<typeof import('../features/packaging/packagingStudio')>(),referencePNG:vi.fn(async()=>'data:image/png;base64,fixture')}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api),image='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="160" height="200"><rect width="160" height="200" fill="lavender"/></svg>');
const product={id:'sku-a',name:'Гранола',code:'SKU-A',version:7,status:'active' as const};
const references=[1,2,3,4].map(n=>({id:'ref-'+n,name:'Референс '+n,image_url:image,width:160,height:200}));
const project={id:'project',title:'Новая упаковка',image_url:image,result_asset_id:'result',version:1,status:'draft'};
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0},mutations:{retry:false}}});const view=render(<QueryClientProvider client={client}><PackagingStudio/></QueryClientProvider>);return {...view,refresh:()=>view.rerender(<QueryClientProvider client={client}><PackagingStudio/></QueryClientProvider>)}}
async function prompt(text='Светлая упаковка с крупным названием'){await screen.findByText('Гранола');fireEvent.change(screen.getByRole('textbox',{name:'Промпт для упаковки'}),{target:{value:text}})}
async function createButton(){const buttons=screen.getAllByRole('button',{name:'Создать упаковку'});const button=buttons[buttons.length-1];await waitFor(()=>expect(button.hasAttribute('disabled')).toBe(false));return button}
beforeEach(()=>{sessionStorage.clear();window.history.replaceState(null,'','/products/design?designSku=sku-a');session.user={roles:['designer'],permissions:['design.read','design.write'],role_names:{},demo:true};request.mockReset();request.mockImplementation(async(path,method,body)=>{
 if(path.startsWith('/catalog-options/'))return {...product,id:path.split('/').at(-1),name:path.endsWith('sku-b')?'Печенье Б':product.name};
 if(path.endsWith('/status'))return {configured:true,codex_available:false,codex_autorun:false};
 if(path.includes('/history?'))return {items:[],has_more:false,next_offset:null};
 if(path.startsWith('/design/assets-page'))return {items:references,has_more:false,next_cursor:null};
 if(path.endsWith('/brief'))return {prompt:'Полное задание',warnings:[]};
 if(path.endsWith('/generate'))return {projects:[project],reused:false};
 if(path==='/design/assets'&&method==='POST')return {id:'uploaded',width:160,height:200};
 if(path.includes('/codex/requests?'))return {items:[]};
 throw new Error('Unexpected '+path+' '+JSON.stringify(body));
})});
describe('packaging prompt studio',()=>{
 it('offers a saved assignment after reload and restores its prompt, settings and references only on request',async()=>{
  session.user={...session.user,id:'designer-a',tenant_id:'tenant-a'};let view=mount();await prompt('Идея, которую нужно сохранить');fireEvent.change(screen.getByLabelText('Цветовая палитра'),{target:{value:'Белый и зелёный'}});
  fireEvent.click(screen.getByRole('button',{name:'Добавить референс'}));const dialog=await screen.findByRole('dialog',{name:'Референсы упаковки'});fireEvent.click(await within(dialog).findByRole('button',{name:'Выбрать референс: Референс 1'}));fireEvent.click(within(dialog).getByRole('button',{name:'Готово · 1 из 3'}));view.unmount();
  view=mount();await screen.findByRole('button',{name:'Восстановить черновик'});expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','');expect(request.mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Восстановить черновик'}));expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','Идея, которую нужно сохранить');expect(screen.getByLabelText('Цветовая палитра')).toHaveProperty('value','Белый и зелёный');expect(screen.getByRole('img',{name:'Референс 1'}).getAttribute('src')).toBe('/api/design/assets/ref-1/image');
 });
 it('keeps saved assignments separate when changing product or account',async()=>{
  session.user={...session.user,id:'designer-a',tenant_id:'tenant-a'};const view=mount();await prompt('Только товар А и пользователь А');window.history.replaceState(null,'','/products/design?designSku=sku-b');view.refresh();await screen.findByText('Печенье Б');expect(screen.queryByRole('button',{name:'Восстановить черновик'})).toBeNull();
  session.user={...session.user,id:'designer-b'};window.history.replaceState(null,'','/products/design?designSku=sku-a');view.refresh();await screen.findByText('Гранола');expect(screen.queryByRole('button',{name:'Восстановить черновик'})).toBeNull();
  session.user={...session.user,id:'designer-a'};view.refresh();await screen.findByRole('button',{name:'Восстановить черновик'});fireEvent.click(screen.getByRole('button',{name:'Восстановить черновик'}));expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','Только товар А и пользователь А');
 });
 it('recovers an uncertain request after reload without automatically launching and retries exactly its stored body',async()=>{
  session.user={...session.user,id:'designer-a',tenant_id:'tenant-a'};const normal=request.getMockImplementation()!;let calls=0;request.mockImplementation((path,method,body)=>path.endsWith('/generate')&&++calls===1?Promise.reject(new Error('Ответ потерян')):normal(path,method,body));let view=mount();await prompt('Не дублировать этот запуск');fireEvent.click(await createButton());await screen.findByRole('button',{name:'Повторить запрос'});const original=request.mock.calls.find(c=>c[0].endsWith('/generate'))![2];view.unmount();
  view=mount();await screen.findByRole('button',{name:'Повторить запрос'});expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('disabled',true);expect(screen.getByRole('button',{name:'Очистить задание'})).toHaveProperty('disabled',true);expect(request.mock.calls.filter(c=>c[0].endsWith('/generate'))).toHaveLength(1);
  fireEvent.click(screen.getByRole('button',{name:'Повторить запрос'}));await screen.findByText(/Готово — упаковка сохранена/);expect(request.mock.calls.filter(c=>c[0].endsWith('/generate'))[1][2]).toEqual(original);expect(JSON.parse(sessionStorage.getItem(packagingDraftKey(session.user,'sku-a')!)!).pending).toBeNull();
 });
 it('retains the original request when the server is still generating rather than clearing it as a SKU conflict',async()=>{
  session.user={...session.user,id:'designer-a',tenant_id:'tenant-a'};const normal=request.getMockImplementation()!;let calls=0;request.mockImplementation((path,method,body)=>path.endsWith('/generate')&&++calls===1?Promise.reject(Object.assign(new Error('В организации уже выполняется генерация упаковки. Дождитесь завершения.'),{status:409})):normal(path,method,body));mount();await prompt();fireEvent.click(await createButton());await screen.findByRole('button',{name:'Повторить запрос'});expect(screen.queryByRole('button',{name:'Обновить данные товара'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Повторить запрос'}));await screen.findByText(/Готово — упаковка сохранена/);const callsMade=request.mock.calls.filter(c=>c[0].endsWith('/generate'));expect(callsMade[1][2]).toEqual(callsMade[0][2]);
 });
 it('clears and restores an assignment without deleting the selected saved project',async()=>{
  session.user={...session.user,id:'designer-a',tenant_id:'tenant-a'};const normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.includes('/history?')?Promise.resolve({items:[project],has_more:false,next_offset:null}):normal(path,method,body));mount();await prompt('Задание перед очисткой');fireEvent.change(screen.getByLabelText('Материал упаковки'),{target:{value:'Картон'}});fireEvent.click(screen.getByRole('button',{name:'Открыть упаковку: Новая упаковка'}));
  fireEvent.click(screen.getByRole('button',{name:'Очистить задание'}));expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','');expect(sessionStorage.getItem(packagingDraftKey(session.user,'sku-a')!)).toBeNull();expect(screen.getByRole('button',{name:'Увеличить упаковку'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Вернуть задание'}));expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','Задание перед очисткой');expect(screen.getByLabelText('Материал упаковки')).toHaveProperty('value','Картон');expect(request.mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
 });
 it('keeps working when browser draft storage is blocked and explains that it cannot preserve edits',async()=>{
  session.user={...session.user,id:'designer-a',tenant_id:'tenant-a'};const spy=vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new Error('Storage blocked')});
  try{mount();await prompt();await screen.findByText('Черновик не сохраняется');fireEvent.click(await createButton());await screen.findByText(/Готово — упаковка сохранена/)}finally{spy.mockRestore()}
 });
 it('does not carry hidden creation instructions into a quick edit of a saved result',async()=>{
  const normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.includes('/history?')?Promise.resolve({items:[{...project,deliverable:'artwork'}],has_more:false,next_offset:null}):normal(path,method,body));mount();await prompt();
  for(const [label,value] of [['Цветовая палитра','Синий'],['Материал упаковки','Пластик'],['Надписи на лицевой стороне','Старый текст'],['Что обязательно сохранить','Старые детали']])fireEvent.change(screen.getByLabelText(label),{target:{value}});
  fireEvent.click(screen.getByRole('button',{name:'Открыть упаковку: Новая упаковка'}));fireEvent.click(screen.getByRole('button',{name:'Светлее фон'}));fireEvent.click(screen.getByRole('button',{name:'Применить изменения'}));await screen.findByText(/Готово — упаковка сохранена/);expect(request.mock.calls.find(c=>c[0].endsWith('/generate'))![2]).toMatchObject({mode:'refine',deliverable:'artwork',palette:'',material:'',front_text:'',preserve:''});
 });
 it('starts a valid assignment with Ctrl Enter and prevents an additional shortcut while the response is pending',async()=>{
  let complete!:(value:unknown)=>void;const result=new Promise(resolve=>{complete=resolve}),normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.endsWith('/generate')?result:normal(path,method,body));mount();await screen.findByText('Гранола');const field=screen.getByRole('textbox',{name:'Промпт для упаковки'});fireEvent.keyDown(field,{key:'Enter',ctrlKey:true});expect(request.mock.calls.some(c=>c[0].endsWith('/generate'))).toBe(false);await prompt();await createButton();fireEvent.keyDown(field,{key:'Enter',ctrlKey:true});fireEvent.keyDown(field,{key:'Enter',metaKey:true});expect(request.mock.calls.filter(c=>c[0].endsWith('/generate'))).toHaveLength(1);await act(async()=>complete({projects:[project]}));await screen.findByText(/Готово — упаковка сохранена/);
 });
 it('compares distinct images and excludes the selected result, duplicate assets and unavailable references',()=>{
  const candidates=comparisonImages(project,[{...references[0],id:'result'},{...references[1],image_url:null},references[2]],[project,{...project,id:'other',result_asset_id:'ref-3'},{...project,id:'third',result_asset_id:'other-render'}]);
  expect(candidates.map(item=>item.id)).toEqual(['ref-3','other-render']);
 });
 it('compares saved packaging variants in read-only mode without business writes',async()=>{
  session.user={...session.user,permissions:['design.read']};const normal=request.getMockImplementation()!;
  request.mockImplementation((path,method,body)=>path.includes('/history?')?Promise.resolve({items:[project,{...project,id:'other',title:'Другой вариант',result_asset_id:'other-render'}],has_more:false,next_offset:null}):normal(path,method,body));
  mount();fireEvent.click(await screen.findByRole('button',{name:'Открыть упаковку: Новая упаковка'}));fireEvent.click(screen.getByRole('button',{name:'Сравнить'}));
  const dialog=await screen.findByRole('dialog',{name:'Сравнение упаковки'});expect(within(dialog).getByRole('img',{name:'Для сравнения: Другой вариант'})).toBeTruthy();expect(within(dialog).getByRole('img',{name:'Результат: Новая упаковка'})).toBeTruthy();expect(within(dialog).queryByRole('button',{name:'Доработать результат'})).toBeNull();
  expect(request.mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
 });
 it('prepares a quick edit from the selected flat artwork, retaining its output type without launching automatically',async()=>{
  const artwork={...project,deliverable:'artwork'},normal=request.getMockImplementation()!;
  request.mockImplementation((path,method,body)=>path.includes('/history?')?Promise.resolve({items:[artwork],has_more:false,next_offset:null}):normal(path,method,body));
  mount();fireEvent.click(await screen.findByRole('button',{name:'Открыть упаковку: Новая упаковка'}));fireEvent.click(screen.getByRole('button',{name:'Светлее фон'}));
  expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value',expect.stringContaining('Сделай фон светлее'));
  expect(screen.getByLabelText('Вид результата')).toHaveProperty('value','artwork');expect(request.mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Применить изменения'}));await screen.findByText(/Готово — упаковка сохранена/);
  expect(request.mock.calls.find(c=>c[0].endsWith('/generate'))![2]).toMatchObject({mode:'refine',deliverable:'artwork',source_asset_ids:['result'],instructions:expect.stringContaining('Сделай фон светлее')});
 });
 it('adds dropped and pasted reference files, preserves them after rejecting overflow, and lets the user remove a pending file',async()=>{
  mount();await prompt();fireEvent.click(screen.getByRole('button',{name:'Добавить референс'}));const dialog=await screen.findByRole('dialog',{name:'Референсы упаковки'}),zone=within(dialog).getByRole('group',{name:'Добавление референсов'});
  const first=new File(['a'],'dropped.png',{type:'image/png'}),second=new File(['b'],'pasted.webp',{type:'image/webp'});
  fireEvent.drop(zone,{dataTransfer:{files:[first]}});fireEvent.paste(zone,{clipboardData:{files:[second]}});expect(within(dialog).getByText('dropped.png')).toBeTruthy();expect(within(dialog).getByText('pasted.webp')).toBeTruthy();
  fireEvent.paste(zone,{clipboardData:{files:[new File(['c'],'extra1.png',{type:'image/png'}),new File(['d'],'extra2.png',{type:'image/png'})]}});expect(within(dialog).getByRole('alert').textContent).toMatch(/не более трёх/);expect(within(dialog).getByText('pasted.webp')).toBeTruthy();expect(within(dialog).queryByText('extra1.png')).toBeNull();
  fireEvent.click(within(dialog).getByRole('button',{name:'Не загружать: dropped.png'}));expect(within(dialog).queryByText('dropped.png')).toBeNull();
  fireEvent.change(within(dialog).getByLabelText('Источник / права на референсы'),{target:{value:'Собственный референс'}});fireEvent.click(within(dialog).getByRole('button',{name:'Загрузить и выбрать'}));await waitFor(()=>expect(screen.queryByRole('dialog',{name:'Референсы упаковки'})).toBeNull());
  expect(request.mock.calls.filter(c=>c[0]==='/design/assets')).toHaveLength(1);expect(request.mock.calls.find(c=>c[0]==='/design/assets')![2]).toMatchObject({name:'pasted.webp'});
 });
 it('requires pending files to fit the remaining reference slots after library selection changes',async()=>{
  mount();await prompt();fireEvent.click(screen.getByRole('button',{name:'Добавить референс'}));const dialog=await screen.findByRole('dialog',{name:'Референсы упаковки'});
  fireEvent.change(within(dialog).getByLabelText('Файлы референсов упаковки'),{target:{files:[new File(['a'],'one.png',{type:'image/png'}),new File(['b'],'two.png',{type:'image/png'})]}});
  for(const n of [1,2])fireEvent.click(await within(dialog).findByRole('button',{name:'Выбрать референс: Референс '+n}));fireEvent.change(within(dialog).getByLabelText('Источник / права на референсы'),{target:{value:'Собственное фото'}});
  expect(within(dialog).getByRole('button',{name:'Загрузить и выбрать'})).toHaveProperty('disabled',true);expect(within(dialog).getByRole('alert').textContent).toMatch(/ещё 1/);
  fireEvent.click(within(dialog).getByRole('button',{name:'Не загружать: two.png'}));expect(within(dialog).getByRole('button',{name:'Загрузить и выбрать'})).toHaveProperty('disabled',false);
 });
 it('clears an obsolete queue warning after refreshing the SKU and preserves the prepared prompt',async()=>{
  const normal=request.getMockImplementation()!;let lookups=0;
  request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true,codex_autorun:true}):path.startsWith('/catalog-options/')?Promise.resolve({...product,version:++lookups===1?7:8}):path.includes('/codex/requests?')?Promise.resolve({items:[{request_id:'old',status:'needs_update',deliverable:'artwork',input:{instructions:'Сохранённый промпт',deliverable:'artwork'},projects:[]}]}):normal(path,method,body));
  mount();await screen.findByText(/Товар изменился после запуска/);fireEvent.click(screen.getByRole('button',{name:'Обновить данные товара'}));await screen.findByText(/Данные товара обновлены/);expect(screen.queryByText(/Товар изменился после запуска/)).toBeNull();expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','Сохранённый промпт');expect(request.mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
 });
 it('shows the server warnings beside the actual brief without starting image generation',async()=>{
  const normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.endsWith('/brief')?Promise.resolve({prompt:'Задание с данными товара',warnings:['Проверьте состав и массу перед согласованием.']}):normal(path,method,body));
  mount();await prompt();fireEvent.click(screen.getByRole('button',{name:'Открыть задание'}));const dialog=await screen.findByRole('dialog',{name:'Задание для ИИ'});expect(within(dialog).getByRole('list',{name:'Что проверить в задании'}).textContent).toContain('Проверьте состав и массу');expect(request.mock.calls.some(c=>c[0].endsWith('/generate'))).toBe(false);
 });
 it('refreshes a conflicting product version without discarding the prompt or creating an automatic retry',async()=>{
  const normal=request.getMockImplementation()!;let lookups=0,saves=0;request.mockImplementation((path,method,body)=>path.startsWith('/catalog-options/')?Promise.resolve({...product,version:++lookups===1?7:8}):path.endsWith('/generate')&&++saves===1?Promise.reject(Object.assign(new Error('Товар изменился'),{status:409})):normal(path,method,body));mount();await prompt('Сохранить эту идею');fireEvent.click(await createButton());await screen.findByText('Товар изменился');fireEvent.click(screen.getByRole('button',{name:'Обновить данные товара'}));await screen.findByText(/Данные товара обновлены/);expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','Сохранить эту идею');expect(request.mock.calls.filter(c=>c[0].endsWith('/generate'))).toHaveLength(1);fireEvent.click(await createButton());await screen.findByText(/Готово — упаковка сохранена/);expect(request.mock.calls.filter(c=>c[0].endsWith('/generate'))[1][2]).toMatchObject({sku_version:8});
 });
 it('blocks mutations for an archived product while keeping the history available',async()=>{
  const normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.startsWith('/catalog-options/')?Promise.resolve({...product,status:'archived'}):normal(path,method,body));mount();await screen.findByText(/Для архивного товара/);expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('disabled',true);expect(screen.getByRole('button',{name:'Добавить референс'})).toHaveProperty('disabled',true);expect(request.mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
 });
 it('finishes checking old jobs even if the user previews a brief during that check',async()=>{
  let recent!:(value:unknown)=>void,brief!:(value:unknown)=>void;const recentPromise=new Promise(done=>{recent=done}),briefPromise=new Promise(done=>{brief=done}),normal=request.getMockImplementation()!;
  request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true,codex_autorun:true}):path.includes('/codex/requests?')?recentPromise:path.endsWith('/brief')?briefPromise:normal(path,method,body));mount();await prompt();fireEvent.click(screen.getByRole('button',{name:'Открыть задание'}));await act(async()=>recent({items:[]}));await act(async()=>brief({prompt:'Проверенное задание',warnings:[]}));await screen.findByText('Проверенное задание');fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Закрыть'}));expect(await createButton()).toHaveProperty('disabled',false);
 });
 it('validates edit sources, quantities, physical dimensions and reference upload limits',()=>{
  expect(()=>packagingPayload(product,{...defaultPackaging,instructions:'Новая упаковка',mode:'refine'},[])).toThrow(/основу/);
  expect(()=>packagingPayload(product,{...defaultPackaging,instructions:'Новая упаковка',width_mm:40.5},[])).toThrow(/Ширина/);
  expect(()=>packagingPayload(product,{...defaultPackaging,instructions:'Новая упаковка',variants:4},[])).toThrow(/трёх/);
  expect(referenceError([new File(['bad'],'bad.svg',{type:'image/svg+xml'})],3)).toMatch(/PNG/);
  expect(referenceError([new File(['png'],'a.png',{type:'image/png'})],0)).toMatch(/не более трёх/);
 });
 it('creates packaging from a prompt without references and sends packaging semantics rather than a product-card request',async()=>{
  mount();await prompt();fireEvent.click(await createButton());await screen.findByText(/Готово — упаковка сохранена/);
  const body=request.mock.calls.find(c=>c[0].endsWith('/generate'))![2];expect(body).toMatchObject({sku_id:'sku-a',sku_version:7,mode:'create',deliverable:'mockup',instructions:'Светлая упаковка с крупным названием',source_asset_ids:[],variants:1});expect(body).not.toHaveProperty('custom_prompt');expect(screen.getByRole('link',{name:'Открыть в PhotoCraft'}).getAttribute('href')).toContain('asset=result');expect(screen.getByRole('link',{name:'Скачать PNG'}).getAttribute('download')).toBe('SKU-A.png');
 });
 it('keeps an idea written before choosing a product',async()=>{
  window.history.replaceState(null,'','/products/design');mount();fireEvent.change(screen.getByRole('textbox',{name:'Промпт для упаковки'}),{target:{value:'Моя идея упаковки'}});fireEvent.click(screen.getByRole('button',{name:'Выбрать товар'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать товар А'}));await screen.findByText('Гранола');expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','Моя идея упаковки');
 });
 it('selects up to three references and sends the explicit primary one first',async()=>{
  mount();await prompt();fireEvent.click(screen.getByRole('button',{name:'Добавить референс'}));const dialog=await screen.findByRole('dialog',{name:'Референсы упаковки'});for(const n of [1,2,3])fireEvent.click(await within(dialog).findByRole('button',{name:'Выбрать референс: Референс '+n}));expect(within(dialog).getByRole('button',{name:'Выбрать референс: Референс 4'})).toHaveProperty('disabled',true);fireEvent.click(within(dialog).getByRole('button',{name:'Готово · 3 из 3'}));fireEvent.click(screen.getAllByRole('button',{name:'Сделать основой'})[0]);fireEvent.click(await createButton());await screen.findByText(/Готово — упаковка сохранена/);expect(request.mock.calls.find(c=>c[0].endsWith('/generate'))![2]).toMatchObject({source_asset_ids:['ref-2','ref-1','ref-3']});
 });
 it('uploads a reference into the chosen product and selects it after the upload lock is released',async()=>{
  mount();await prompt();fireEvent.click(screen.getByRole('button',{name:'Добавить референс'}));const dialog=await screen.findByRole('dialog',{name:'Референсы упаковки'});fireEvent.change(within(dialog).getByLabelText('Файлы референсов упаковки'),{target:{files:[new File(['png'],'reference.png',{type:'image/png'})]}});fireEvent.change(within(dialog).getByLabelText('Источник / права на референсы'),{target:{value:'Собственное фото'}});fireEvent.click(within(dialog).getByRole('button',{name:'Загрузить и выбрать'}));await waitFor(()=>expect(screen.queryByRole('dialog',{name:'Референсы упаковки'})).toBeNull());await screen.findByRole('img',{name:'reference.png'});fireEvent.click(await createButton());await screen.findByText(/Готово — упаковка сохранена/);expect(request.mock.calls.find(c=>c[0].endsWith('/generate'))![2]).toMatchObject({source_asset_ids:['uploaded']});expect(request.mock.calls.find(c=>c[0]==='/design/assets')![2]).toMatchObject({sku_id:'sku-a',rights:'Собственное фото'});
 });
 it('uses a saved variant as the sole editing basis and preserves the old variant',async()=>{
  const normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.includes('/history?')?Promise.resolve({items:[project],has_more:false,next_offset:null}):normal(path,method,body));mount();await screen.findByText('Гранола');fireEvent.click(await screen.findByRole('button',{name:'Открыть упаковку: Новая упаковка'}));fireEvent.click(screen.getByRole('button',{name:'Изменить промптом'}));expect(screen.getByRole('button',{name:'Применить изменения'})).toHaveProperty('disabled',true);fireEvent.change(screen.getByRole('textbox',{name:'Промпт для упаковки'}),{target:{value:'Сделай фон светлее'}});fireEvent.click(screen.getByRole('button',{name:'Применить изменения'}));await screen.findByText(/Готово — упаковка сохранена/);expect(request.mock.calls.find(c=>c[0].endsWith('/generate'))![2]).toMatchObject({mode:'refine',source_asset_ids:['result'],instructions:'Сделай фон светлее'});expect(screen.getByRole('button',{name:'Открыть упаковку: Новая упаковка'})).toBeTruthy();
 });
 it('passes flat artwork, dimensions, front text and requested variants into the immutable launch',async()=>{
  mount();await prompt();expect(screen.getByText(/Настройки упаковки/).closest('details')?.open).toBe(true);fireEvent.change(screen.getByLabelText('Вид результата'),{target:{value:'artwork'}});fireEvent.change(screen.getByLabelText('Ширина лицевой стороны, мм'),{target:{value:'150'}});fireEvent.change(screen.getByLabelText('Надписи на лицевой стороне'),{target:{value:'Гранола'}});fireEvent.change(screen.getByLabelText('Количество вариантов упаковки'),{target:{value:'3'}});fireEvent.click(await createButton());await screen.findByText(/Готово — упаковка сохранена/);expect(request.mock.calls.find(c=>c[0].endsWith('/generate'))![2]).toMatchObject({deliverable:'artwork',width_mm:150,front_text:'Гранола',variants:3});
 });
 it('retries an unconfirmed response with the same body and blocks editing until it is resolved',async()=>{
  let calls=0;const normal=request.getMockImplementation()!;request.mockImplementation(async(path,method,body)=>{if(path.endsWith('/generate')){if(++calls===1)throw new Error('Связь прервалась');return {projects:[project]}}return normal(path,method,body)});mount();await prompt();fireEvent.click(await createButton());await screen.findByRole('button',{name:'Повторить запрос'});expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('disabled',true);fireEvent.click(screen.getByRole('button',{name:'Повторить запрос'}));await screen.findByText(/Готово — упаковка сохранена/);const requests=request.mock.calls.filter(c=>c[0].endsWith('/generate'));expect(requests).toHaveLength(2);expect(requests[1][2]).toEqual(requests[0][2]);
 });
 it('starts an automatic queued generation and shows the polled result',async()=>{
  const normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true,codex_autorun:true}):path.endsWith('/codex/requests')?Promise.resolve({request_id:'job',status:'waiting_for_codex',projects:[],run:{state:'queued'}}):path.endsWith('/codex/requests/job')?Promise.resolve({request_id:'job',status:'completed',projects:[project]}):normal(path,method,body));mount();await prompt();fireEvent.click(await createButton());await screen.findByText('Запрос в очереди');await screen.findByText(/Готово — упаковка сохранена/,{},{timeout:4000});expect(request.mock.calls.some(c=>c[0].endsWith('/generate'))).toBe(false);
 });
 it('restores a failed packaging launch and retries the original job rather than creating a duplicate',async()=>{
  const normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true,codex_autorun:true}):path.includes('/codex/requests?')?Promise.resolve({items:[{request_id:'job',status:'waiting_for_codex',deliverable:'mockup',input:{instructions:'Исходный промпт',request_id:'must-not-leak'},projects:[],run:{state:'failed',error:'Не удалось завершить'}}]}):path.endsWith('/job/run')?Promise.resolve({request_id:'job',status:'completed',projects:[project]}):normal(path,method,body));mount();await screen.findByText('Не удалось завершить');expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','Исходный промпт');fireEvent.click(screen.getByRole('button',{name:'Открыть задание'}));await screen.findByText('Полное задание');expect(request.mock.calls.find(c=>c[0].endsWith('/brief'))![2]).not.toHaveProperty('request_id');fireEvent.click(screen.getByRole('dialog').querySelector('[aria-label="Закрыть"]')!);fireEvent.click(screen.getByRole('button',{name:'Повторить этот запуск'}));await screen.findByText(/Готово — упаковка сохранена/);expect(request.mock.calls.some(c=>c[0].endsWith('/codex/requests')&&c[1]==='POST')).toBe(false);
 });
 it('does not restore a photo/product-card job as packaging',async()=>{
  const normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true,codex_autorun:true}):path.includes('/codex/requests?')?Promise.resolve({items:[{request_id:'photo-job',status:'waiting_for_codex',deliverable:'product_card',input:{instructions:'Чужой промпт'},projects:[],run:{state:'running'}}]}):normal(path,method,body));mount();await prompt();expect(screen.queryByText(/Восстановлен незавершённый/)).toBeNull();expect(await createButton()).toHaveProperty('disabled',false);
 });
 it('clears the previous product and ignores its late generation response after a SKU change',async()=>{
  let resolve!:(value:unknown)=>void;const delayed=new Promise(done=>{resolve=done}),normal=request.getMockImplementation()!;request.mockImplementation((path,method,body)=>path.endsWith('/generate')?delayed:normal(path,method,body));const view=mount();await prompt();fireEvent.click(await createButton());window.history.replaceState(null,'','/products/design?designSku=sku-b');view.refresh();await screen.findByText('Печенье Б');await act(async()=>resolve({projects:[project]}));expect(screen.queryByText(/Готово — упаковка сохранена/)).toBeNull();expect(screen.queryByRole('button',{name:'Увеличить упаковку'})).toBeNull();expect(screen.getByRole('textbox',{name:'Промпт для упаковки'})).toHaveProperty('value','');
 });
 it('keeps generation disabled for read-only and archived products, and makes no business writes on load',async()=>{
  session.user={...session.user,permissions:['design.read']};mount();await screen.findByText('Гранола');expect(screen.getByText(/Режим просмотра/)).toBeTruthy();expect(screen.getAllByRole('button',{name:'Создать упаковку'}).every(button=>(button as HTMLButtonElement).disabled)).toBe(true);expect(request.mock.calls.every(c=>!c[1]||c[1]==='GET')).toBe(true);
 });
});
