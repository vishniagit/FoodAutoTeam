import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {PackagingAIWorkspace} from '../components/PackagingAIWorkspace';
import type {User} from '../lib/types';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../components/PagedCatalogPicker',()=>({PagedCatalogPicker:({onChange,disabled}:{onChange:(value:unknown)=>void;disabled:boolean})=><button disabled={disabled} onClick={()=>onChange({id:'sku',name:'Гранола',code:'SKU-1',version:7,status:'active'})}>Выбрать гранолу</button>}));
const request=vi.mocked(api);
const user=():User=>({roles:['designer'],permissions:['design.read','design.write','catalog.read'],role_names:{},demo:false});
const asset={id:'reference',name:'Упаковка гранолы',width:64,height:64,image_url:null};
const result={projects:[{id:'project',title:'Новая упаковка',image_url:'/api/design/assets/result/image',version:1,result_asset_id:'result'}],reused:false};
beforeEach(()=>{window.history.replaceState(null,'','/');request.mockReset();request.mockImplementation(async path=>{
 if(path.endsWith('/status'))return {configured:true};
 if(path.startsWith('/design/assets-page'))return {items:[asset],has_more:false,next_cursor:null};
 if(path.startsWith('/design/packaging-ai/history'))return {items:[],has_more:false,next_offset:null};
 if(path.startsWith('/design/packaging-ai/codex/requests?'))return {items:[]};
 if(path.endsWith('/brief'))return {prompt:'Бриф для гранолы',warnings:[],reference_count:1,mode:'create',variants:1};
 if(path.endsWith('/generate'))return result;
 throw Error('Unexpected request '+path);
});});

it('restores the selected product from the page URL after a reload',async()=>{
 window.history.replaceState(null,'','/?designSku=sku');const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path==='/catalog-options/sku'?Promise.resolve({id:'sku',name:'Гранола',code:'SKU-1',version:7,status:'active'}):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 await screen.findByRole('button',{name:'Упаковка гранолы'});
 expect(request.mock.calls.some(([path])=>path.startsWith('/design/packaging-ai/history?sku_id=sku'))).toBe(true);
});

it('generates from the explicit product and reference, locks concurrent clicks, then shows saved PNG',async()=>{
 let resolve!:(value:unknown)=>void;const pending=new Promise(r=>{resolve=r;});const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.endsWith('/generate')?pending:normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 fireEvent.click(await screen.findByRole('button',{name:'Упаковка гранолы'}));
 const generate=screen.getByRole('button',{name:'Сгенерировать 1 вариант'});
 await waitFor(()=>expect(generate.hasAttribute('disabled')).toBe(false));
 await screen.findByDisplayValue('Бриф для гранолы');
 act(()=>{fireEvent.click(generate);fireEvent.click(generate);});
 const calls=request.mock.calls.filter(([path])=>path.endsWith('/generate'));
 expect(calls).toHaveLength(1);
 expect(calls[0][1]).toBe('POST');
 expect(calls[0][2]).toMatchObject({sku_id:'sku',sku_version:7,source_asset_ids:['reference'],variants:1});
 await act(async()=>resolve(result));
 expect(await screen.findByText('Новая упаковка')).toBeTruthy();
 expect(screen.getByRole('link',{name:'Открыть PNG'}).getAttribute('href')).toBe(result.projects[0].image_url);
});

it('restores a running generation after reopening the product and shows its placeholders',async()=>{
 const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true,codex_autorun:true}):path.startsWith('/design/packaging-ai/codex/requests?')?Promise.resolve({items:[{request_id:'restored-job',status:'waiting_for_codex',projects:[],input:{variants:2},run:{state:'running',started_at:Date.now()/1000}}]}):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 expect(await screen.findByText(/Codex рисует изображения/)).toBeTruthy();
 expect(screen.getAllByText(/Генерируем вариант/)).toHaveLength(2);
 expect(screen.getByRole('button',{name:'Идёт генерация…'}).hasAttribute('disabled')).toBe(true);
 expect(request.mock.calls.some(([path,method])=>method==='POST'&&!path.endsWith('/brief'))).toBe(false);
});

it('offers a retry when the headless generation failed',async()=>{
 const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true,codex_autorun:true}):path.startsWith('/design/packaging-ai/codex/requests?')?Promise.resolve({items:[{request_id:'job',status:'waiting_for_codex',projects:[],run:{state:'failed',error:'Codex создал 0 из 1 изображений.'}}]}):path.endsWith('/job/run')?Promise.resolve({request_id:'job',status:'waiting_for_codex',projects:[],run:{state:'queued',started_at:Date.now()/1000}}):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);fireEvent.click(screen.getByText('Выбрать гранолу'));
 await screen.findByText('Codex создал 0 из 1 изображений.');
 fireEvent.click(screen.getByRole('button',{name:'Повторить'}));
 expect(await screen.findByText(/В очереди/)).toBeTruthy();
 expect(request.mock.calls.find(([path])=>path.endsWith('/job/run'))![1]).toBe('POST');
});

it('falls back to the chat command when automatic Codex runs are off',async()=>{
 const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true}):path.startsWith('/design/packaging-ai/codex/requests?')?Promise.resolve({items:[{request_id:'job',status:'waiting_for_codex',projects:[],run:null}]}):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);fireEvent.click(screen.getByText('Выбрать гранолу'));
 expect(await screen.findByText('Обработай заявку job')).toBeTruthy();
});

it('builds the prompt from the settings and sends a manual edit with the generation',async()=>{
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 await screen.findByRole('button',{name:'Упаковка гранолы'});
 fireEvent.change(screen.getByLabelText('Для кого продукт'),{target:{value:'Спортсмены'}});
 fireEvent.change(screen.getByLabelText('Цветовая палитра'),{target:{value:'Белый и зелёный'}});
 const prompt=await screen.findByDisplayValue('Бриф для гранолы');
 const call=request.mock.calls.findLast(([path])=>path.endsWith('/brief'))!;
 expect(call[2]).toMatchObject({source_asset_ids:[],mode:'create',audience:'Спортсмены',palette:'Белый и зелёный'});
 await screen.findByDisplayValue('Бриф для гранолы');fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 await screen.findByText('Новая упаковка');
 expect(request.mock.calls.find(([path])=>path.endsWith('/generate'))![2]).toMatchObject({source_asset_ids:[],custom_prompt:''});
 fireEvent.change(prompt,{target:{value:'Мой промт'}});
 expect(screen.getByText('изменён вручную')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 await waitFor(()=>expect(request.mock.calls.filter(([path])=>path.endsWith('/generate'))).toHaveLength(2));
 expect(request.mock.calls.filter(([path])=>path.endsWith('/generate'))[1][2]).toMatchObject({custom_prompt:'Мой промт'});
 fireEvent.click(screen.getByRole('button',{name:'Вернуть автоматический'}));
 expect(screen.getByDisplayValue('Бриф для гранолы')).toBeTruthy();
});

it('restores saved designs and uses an explicit saved image as the primary refinement source',async()=>{
 const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.startsWith('/design/packaging-ai/history')?Promise.resolve({items:result.projects,has_more:false,next_offset:null}):normal(path,method,body));
 
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 await screen.findByRole('button',{name:'Доработать этот вариант'});
 fireEvent.click(screen.getByRole('button',{name:'Доработать этот вариант'}));
 expect(screen.getByRole('radio',{name:'Доработать образец'}).getAttribute('aria-checked')).toBe('true');
 expect(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}).hasAttribute('disabled')).toBe(true);
 fireEvent.change(screen.getByLabelText('Пожелания к дизайну'),{target:{value:'Сделать фон светлее'}});
 await screen.findByDisplayValue('Бриф для гранолы');fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 await waitFor(()=>expect(request.mock.calls.some(([path])=>path.endsWith('/generate'))).toBe(true));
 expect(request.mock.calls.find(([path])=>path.endsWith('/generate'))![2]).toMatchObject({source_asset_ids:['result'],mode:'refine',instructions:'Сделать фон светлее'});
});

it('sends the explicitly chosen primary reference first',async()=>{
 const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.startsWith('/design/assets-page')?Promise.resolve({items:[asset,{...asset,id:'second',name:'Второй образец'}],has_more:false,next_cursor:null}):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 fireEvent.click(await screen.findByRole('button',{name:'Упаковка гранолы'}));
 fireEvent.click(screen.getByRole('button',{name:'Второй образец'}));
 fireEvent.click(screen.getByRole('button',{name:'Сделать основным'}));
 await screen.findByDisplayValue('Бриф для гранолы');
 await screen.findByDisplayValue('Бриф для гранолы');fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 await screen.findByText('Новая упаковка');
 expect(request.mock.calls.find(([path])=>path.endsWith('/generate'))![2]).toMatchObject({source_asset_ids:['second','reference']});
});

it('starts a Codex generation straight from the page',async()=>{
 const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.endsWith('/status')?Promise.resolve({configured:false,codex_available:true,codex_autorun:true}):path.endsWith('/codex/requests')?Promise.resolve({request_id:'codex-job',status:'waiting_for_codex',projects:[],run:{state:'queued',started_at:Date.now()/1000}}):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 const generate=await screen.findByRole('button',{name:'Сгенерировать 1 вариант'});
 await waitFor(()=>expect(generate.hasAttribute('disabled')).toBe(false));
 fireEvent.click(generate);
 await screen.findByText(/В очереди/);
 expect(screen.queryByText(/Обработай заявку/)).toBeNull();
 expect(request.mock.calls.some(([path])=>path.endsWith('/generate'))).toBe(false);
 expect(request.mock.calls.find(([path])=>path.endsWith('/codex/requests'))![2]).toMatchObject({source_asset_ids:[],sku_id:'sku'});
});

it('validates physical dimensions and passes the flat artwork specification into the brief',async()=>{
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 fireEvent.click(screen.getByRole('button',{name:/Плоская лицевая сторона/}));
 fireEvent.change(screen.getByLabelText('Ширина макета, мм'),{target:{value:'10'}});
 expect(screen.getByText(/Ширина 40–400 мм/)).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Ширина макета, мм'),{target:{value:'150'}});
 fireEvent.change(screen.getByLabelText('Высота макета, мм'),{target:{value:'240'}});
 fireEvent.change(screen.getByLabelText(/Текст на лицевой стороне/),{target:{value:'Для хорошего утра'}});
 await screen.findByDisplayValue('Бриф для гранолы');
 expect(request.mock.calls.findLast(([path])=>path.endsWith('/brief'))![2]).toMatchObject({deliverable:'artwork',width_mm:150,height_mm:240,front_text:'Для хорошего утра'});
});

it('opens the saved artwork in a large preview and exposes the package download',async()=>{
 const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.startsWith('/design/packaging-ai/history')?Promise.resolve({items:result.projects,has_more:false,next_offset:null}):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 fireEvent.click(await screen.findByRole('button',{name:'Рассмотреть макет: Новая упаковка'}));
 expect(screen.getByRole('dialog',{name:'Просмотр макета'})).toBeTruthy();
 expect(screen.getByRole('link',{name:'Скачать пакет макета'}).getAttribute('href')).toBe('/api/design/packaging-ai/projects/project/package');
});

it('keeps the request ID after an ambiguous error so a retry cannot save duplicate projects',async()=>{
 const normal=request.getMockImplementation()!;let attempts=0;
 request.mockImplementation((path,method,body)=>path.endsWith('/generate')?(++attempts===1?Promise.reject(Error('Ответ потерян')):Promise.resolve(result)):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));fireEvent.click(await screen.findByRole('button',{name:'Упаковка гранолы'}));
 await screen.findByDisplayValue('Бриф для гранолы');fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 await screen.findByText('Ответ потерян');
 await screen.findByDisplayValue('Бриф для гранолы');fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 await screen.findByText('Новая упаковка');
 const calls=request.mock.calls.filter(([path])=>path.endsWith('/generate'));
 expect(calls).toHaveLength(2);
 expect((calls[0][2] as {request_id:string}).request_id).toBe((calls[1][2] as {request_id:string}).request_id);
});

it('does not expose a late generation result after the user session changes',async()=>{
 let resolve!:(value:unknown)=>void;const pending=new Promise(r=>{resolve=r;});const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.endsWith('/generate')?pending:normal(path,method,body));
 const notify=vi.fn();const view=render(<PackagingAIWorkspace user={user()} notify={notify}/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));fireEvent.click(await screen.findByRole('button',{name:'Упаковка гранолы'}));
 await screen.findByDisplayValue('Бриф для гранолы');fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 view.rerender(<PackagingAIWorkspace user={user()} notify={notify}/>);
 await act(async()=>resolve(result));
 expect(screen.queryByText('Новая упаковка')).toBeNull();expect(notify).not.toHaveBeenCalled();
});

it('creates product-card artwork with its own format, texts and history',async()=>{
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()} cardStudio/>);
 expect(screen.queryByLabelText('Ширина макета, мм')).toBeNull();
 fireEvent.click(screen.getByText('Выбрать гранолу'));
 await screen.findByRole('button',{name:'Упаковка гранолы'});
 fireEvent.click(screen.getByRole('button',{name:/Инфографика/}));
 fireEvent.change(screen.getByLabelText('Надписи на карточке'),{target:{value:'Хрустящий завтрак'}});
 await screen.findByDisplayValue('Бриф для гранолы');fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 await waitFor(()=>expect(request.mock.calls.some(([path])=>path.endsWith('/generate'))).toBe(true));
 expect(request.mock.calls.find(([path])=>path.endsWith('/generate'))![2]).toMatchObject({deliverable:'product_card',card_kind:'features',front_text:'Хрустящий завтрак'});
 expect(request.mock.calls.some(([path])=>path.includes('kind=product_card'))).toBe(true);
});
it('edits a saved card as a new variant and retains its original format',async()=>{
 const normal=request.getMockImplementation()!;
 request.mockImplementation((path,method,body)=>path.startsWith('/design/packaging-ai/history')?Promise.resolve({items:[{...result.projects[0],deliverable:'product_card',card_kind:'lifestyle'}],has_more:false,next_offset:null}):normal(path,method,body));
 render(<PackagingAIWorkspace user={user()} notify={vi.fn()} cardStudio/>);
 fireEvent.click(screen.getByText('Выбрать гранолу'));fireEvent.click(await screen.findByRole('button',{name:'Доработать этот вариант'}));
 expect(screen.getByRole('button',{name:/Фото в окружении/}).getAttribute('aria-pressed')).toBe('true');
 expect(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}).hasAttribute('disabled')).toBe(true);
 fireEvent.change(screen.getByLabelText('Что создать или изменить'),{target:{value:'Убрать лишний декор'}});
 await screen.findByDisplayValue('Бриф для гранолы');fireEvent.click(screen.getByRole('button',{name:'Сгенерировать 1 вариант'}));
 await waitFor(()=>expect(request.mock.calls.some(([path])=>path.endsWith('/generate'))).toBe(true));
 expect(request.mock.calls.find(([path])=>path.endsWith('/generate'))![2]).toMatchObject({deliverable:'product_card',card_kind:'lifestyle',mode:'refine',source_asset_ids:['result'],instructions:'Убрать лишний декор'});
});
