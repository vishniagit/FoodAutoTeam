import {useState} from 'react';
import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {PromptImageStudio} from '../features/photo-editor/PromptImageStudio';
import type {PhotoSelection} from '../features/photo-editor/SourcePhotoPicker';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const sku={id:'brand-sku',name:'Печенье SLIM TEAM',code:'BRAND-1',version:2,status:'active' as const};
const reference={id:'original-card',sku_id:sku.id,name:'Базовая карточка',image_url:'/api/design/assets/original-card/image',width:600,height:800};
const project={id:'result',title:'Готовая карточка',image_url:'/api/design/assets/result/image',result_asset_id:'result'};
const onSelect=vi.fn();
const props={sku,busy:false,canChoose:true,writable:true,page:{items:[],has_more:false,next_cursor:null},libraryError:'',onChoose:vi.fn(),onUpload:vi.fn(),onOpen:vi.fn(),onRefresh:vi.fn(),canBack:false,onBack:vi.fn(),onNext:vi.fn(),onGenerated:vi.fn(),onOpenAsset:vi.fn()};
function Harness({product=sku,writable=true}:{product?:typeof sku;writable?:boolean}){const [selection,setSelection]=useState<PhotoSelection|null>(null);return <PromptImageStudio {...props} sku={product} writable={writable} selection={selection} onSelect={asset=>{onSelect(asset);setSelection({kind:'asset',asset});}}/>;}
beforeEach(()=>{vi.clearAllMocks();vi.mocked(api).mockReset().mockImplementation(async(path,method)=>path.endsWith('/status')?{configured:false,codex_available:true,codex_autorun:true}:path.startsWith('/design/packaging-ai/base-card?')?{brand_supported:true,available:true,photo_url:'/fixture/original.png'}:path==='/design/packaging-ai/base-card'?reference:method==='POST'?{projects:[project]}:{items:[]});});

it('sends the actual base card with a described SlimTeam preset, without launching on selection',async()=>{
 render(<Harness/>);
 fireEvent.click(await screen.findByRole('button',{name:'Шаблон SlimTeam: Главная карточка'}));
 expect(screen.getByRole('textbox',{name:'Промпт для изображения'})).toHaveProperty('value',expect.stringContaining('логотип SLIM TEAM'));
 expect(screen.getByRole('button',{name:'Создать изображение'})).toHaveProperty('disabled',true);
 expect(vi.mocked(api).mock.calls.filter(row=>row[1]==='POST')).toHaveLength(0);
 fireEvent.click(screen.getByRole('button',{name:'Добавить базовую карточку'}));
 await waitFor(()=>expect(screen.getByRole('button',{name:'Создать изображение'})).toHaveProperty('disabled',false));
 fireEvent.click(screen.getByRole('button',{name:'Создать изображение'}));
 await screen.findByAltText('Изображение, созданное по промпту');
 expect(api).toHaveBeenCalledWith('/design/packaging-ai/codex/requests','POST',expect.objectContaining({source_asset_ids:['original-card'],keep_brand_logo:true,mode:'create',card_kind:'hero',custom_prompt:expect.stringContaining('логотип SLIM TEAM')}),expect.anything());
});

it('does not allow a reader to import a card or apply a preset',async()=>{
 render(<Harness writable={false}/>);
 expect(await screen.findByRole('button',{name:'Добавить базовую карточку'})).toHaveProperty('disabled',true);
 expect(screen.getByRole('button',{name:'Шаблон SlimTeam: Инфографика'})).toHaveProperty('disabled',true);
 expect(vi.mocked(api).mock.calls.filter(row=>row[1]==='POST')).toHaveLength(0);
});

it('shows a failed source import and keeps generation blocked until a reference exists',async()=>{
 const normal=vi.mocked(api).getMockImplementation()!;vi.mocked(api).mockImplementation((path,method,body,options)=>path==='/design/packaging-ai/base-card'?Promise.reject(Error('Фото временно недоступно')):normal(path,method,body,options));
 render(<Harness/>);fireEvent.click(await screen.findByRole('button',{name:'Шаблон SlimTeam: В окружении'}));
 fireEvent.click(screen.getByRole('button',{name:'Добавить базовую карточку'}));
 await screen.findByText('Фото временно недоступно');
 expect(screen.getByRole('button',{name:'Создать изображение'})).toHaveProperty('disabled',true);
 expect(screen.getByRole('button',{name:'Добавить базовую карточку'})).toHaveProperty('disabled',false);
});

it('does not attach an old reference when the selected product changes during import',async()=>{
 let finish:(value:unknown)=>void=()=>{};const normal=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation((path,method,body,options)=>path==='/design/packaging-ai/base-card'?new Promise(resolve=>{finish=resolve;}):normal(path,method,body,options));
 const view=render(<Harness/>);fireEvent.click(await screen.findByRole('button',{name:'Добавить базовую карточку'}));
 view.rerender(<Harness product={{...sku,id:'different',name:'Другой товар'}}/>);
 await act(async()=>finish(reference));expect(onSelect).not.toHaveBeenCalled();expect(screen.getByText('Другой товар')).toBeTruthy();
});
