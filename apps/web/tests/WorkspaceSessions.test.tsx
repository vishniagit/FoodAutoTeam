import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {FoodSpecsWorkspace} from '../components/FoodSpecsWorkspace';
import {DesignerWorkspace} from '../components/DesignerWorkspace';
import {api} from '../lib/api';
import type {SKU,User} from '../lib/types';

vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../components/PagedCatalogPicker',()=>({PagedCatalogPicker:({onChange}:{onChange:(option:{id:string;code:string;name:string;version:number;status:'active'})=>void})=><div>{['a','b'].map(id=><button key={id} type="button" onClick={()=>onChange({id,code:id,name:'Товар '+id,version:1,status:'active'})}>Выбрать {id}</button>)}</div>}));
const user:User={roles:['head'],permissions:['catalog.read','catalog.write','design.read','design.write'],role_names:{},demo:true};
const skus:SKU[]=['a','b'].map(id=>({id,code:id,name:'Товар '+id,category:'food',brand:'brand',ean:null,stock:0,price:'1',channels:[],status:'active',version:1}));
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
const spec=(id:string,ingredients:string)=>({version:1,sku_id:id,sku_status:'active',facts_confirmed:false,allergens:[],missing_fields:[],technical_complete:false,ingredients,storage:null,manufacturer_name:null,manufacturer_address:null,source_note:null,energy_kcal:null,protein_g:null,fat_g:null,carbs_g:null,net_weight_g:null,shelf_life_days:null});
beforeEach(()=>{vi.mocked(api).mockReset();});
describe('workspace sessions',()=>{
 it('ignores a late specification after selecting another SKU',async()=>{
  const a=deferred<ReturnType<typeof spec>>();vi.mocked(api).mockImplementation(url=>url==='/food-specs/a'?a.promise:Promise.resolve(spec('b','Состав B')) as ReturnType<typeof api>);
  render(<FoodSpecsWorkspace user={user} skus={skus}/>);
  fireEvent.click(screen.getByRole('button',{name:'Выбрать a'}));fireEvent.click(screen.getByRole('button',{name:'Выбрать b'}));
  await screen.findByDisplayValue('Состав B');
  await act(async()=>a.resolve(spec('a','Устаревший состав A')));
  expect(screen.queryByDisplayValue('Устаревший состав A')).toBeNull();expect(screen.getByDisplayValue('Состав B')).toBeTruthy();
 });
 it('does not restore an old editable draft after a user switch during save',async()=>{
  const notify=vi.fn();const save=deferred<ReturnType<typeof spec>>();vi.mocked(api).mockImplementation((_url,method)=>method==='PUT'?save.promise:Promise.resolve(spec('a','Текущий состав')) as ReturnType<typeof api>);
  const {rerender}=render(<FoodSpecsWorkspace user={user} skus={skus} notify={notify}/>);fireEvent.click(screen.getByRole('button',{name:'Выбрать a'}));await screen.findByDisplayValue('Текущий состав');
  fireEvent.click(screen.getByRole('button',{name:/Сохранить/}));
  rerender(<FoodSpecsWorkspace user={{...user,roles:['viewer'],permissions:['catalog.read']}} skus={skus} notify={notify}/>);fireEvent.click(screen.getByRole('button',{name:'Выбрать a'}));await screen.findByDisplayValue('Текущий состав');
  await act(async()=>save.resolve(spec('a','Ответ прежнему пользователю')));
  expect(notify).not.toHaveBeenCalled();expect(screen.queryByDisplayValue('Ответ прежнему пользователю')).toBeNull();expect((screen.getByDisplayValue('Текущий состав').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
 });
 it('invalidates PNG readiness and ignores an earlier image callback after composition changes',async()=>{
  const images:{onload:(()=>void)|null;onerror:(()=>void)|null;src:string;width:number;height:number}[]=[];
  class FixtureImage{onload:(()=>void)|null=null;onerror:(()=>void)|null=null;src='';width=600;height=600;constructor(){images.push(this);}}
  vi.stubGlobal('Image',FixtureImage);
  const ctx={fillStyle:'',font:'',fillRect:vi.fn(),fillText:vi.fn(),drawImage:vi.fn(),measureText:()=>({width:20})};
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue(ctx as unknown as CanvasRenderingContext2D);
  const asset={id:'photo',sku_id:'a',name:'Фото',kind:'source',rights:'Own',width:600,height:600};
  const preset={id:'preset',name:'Brand',background:'#fff',accent:'#000',text_color:'#000',font:'Arial',version:1};
  const page=(items:unknown[])=>({items,has_more:false,next_cursor:null,as_of:'2026-10-06T02:00:00Z'});
  vi.mocked(api).mockImplementation(url=>Promise.resolve(url.startsWith('/design/assets-page')?page([asset]):url.startsWith('/design/presets-page')?page([preset]):url==='/design-read/assets/photo'?asset:url==='/design-read/presets/preset'?preset:page([])) as ReturnType<typeof api>);
  try{
   render(<DesignerWorkspace user={user} notify={()=>{}} onChange={async()=>{}}/>);
   fireEvent.click(screen.getByRole('button',{name:'Выбрать a'}));await screen.findByRole('option',{name:'Фото'});fireEvent.change(screen.getByLabelText('Исходное фото'),{target:{value:'photo'}});await screen.findByRole('option',{name:'Brand · v1'});fireEvent.change(screen.getByLabelText('Бренд-пресет'),{target:{value:'preset'}});await screen.findByText(/Выбран пресет Brand/);await waitFor(()=>expect(images.length).toBe(1));const save=screen.getByRole('button',{name:/Сохранить макет/});expect((save as HTMLButtonElement).disabled).toBe(true);
   act(()=>images[0].onload?.());expect((save as HTMLButtonElement).disabled).toBe(false);
   fireEvent.change(screen.getByLabelText('Заголовок изображения'),{target:{value:'Новый заголовок'}});
   expect((save as HTMLButtonElement).disabled).toBe(true);act(()=>images[0].onload?.());expect((save as HTMLButtonElement).disabled).toBe(true);
   act(()=>images[1].onload?.());expect((save as HTMLButtonElement).disabled).toBe(false);
  }finally{vi.unstubAllGlobals();}
 });
});
