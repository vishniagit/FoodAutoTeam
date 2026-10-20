import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {FoodSpecsWorkspace} from '../components/FoodSpecsWorkspace';
import {PackagingWorkspace} from '../components/PackagingWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api),notify=vi.fn();
const user:User={roles:['head'],permissions:['catalog.read','catalog.write','design.read','design.write'],role_names:{},demo:false};
const chosen={id:'sku-1001',code:'SKU1001',name:'Off-page product',version:7,status:'active'};
const first=Array.from({length:25},(_,index)=>({id:'sku-'+index,code:'SKU'+index,name:'Page product '+index,version:1,status:'active'}));
const spec={version:4,sku_id:chosen.id,sku_status:'active',facts_confirmed:false,allergens:[],missing_fields:[],technical_complete:false,ingredients:'Chosen ingredients',storage:null,manufacturer_name:null,manufacturer_address:null,source_note:null,energy_kcal:null,protein_g:null,fat_g:null,carbs_g:null,net_weight_g:null,shelf_life_days:null};
function page(items=first,has_more=false){return {items,has_more,next_cursor:has_more?'page-two':null,as_of:'2030-01-01T00:00:00Z'};}
beforeEach(()=>{request.mockReset();notify.mockReset();request.mockImplementation(async(path)=>path.startsWith('/catalog-page?')?page(path.includes('cursor=')?[chosen]:first,!path.includes('cursor=')):path.startsWith('/catalog-options/')?chosen:path.startsWith('/food-specs/')?spec:[]);});
async function selectOffpage(){await screen.findByRole('button',{name:'Выбрать SKU0 · Page product 0'});fireEvent.click(screen.getByRole('button',{name:'Следующая страница товаров'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU1001 · Off-page product'}));await screen.findByText(/Выбрана версия 7/);}
describe('Real bounded picker in food and packaging forms',()=>{
 it('SKU1001 explicitly selected from next 25-item page stays selected outside search results',async()=>{
  render(<FoodSpecsWorkspace user={user} notify={notify}/>);await screen.findByRole('button',{name:'Выбрать SKU0 · Page product 0'});expect(request.mock.calls.some(call=>call[0].startsWith('/food-specs/'))).toBe(false);await selectOffpage();await screen.findByDisplayValue('Chosen ingredients');fireEvent.change(screen.getByLabelText('Поиск товара для выбора'),{target:{value:'other'}});fireEvent.click(screen.getByRole('button',{name:'Найти товары для выбора'}));await screen.findByRole('button',{name:'Выбрать SKU0 · Page product 0'});expect(screen.getByDisplayValue('Chosen ingredients')).toBeTruthy();expect(within(screen.getByLabelText('Выбранный товар')).getByText('SKU1001 · Off-page product')).toBeTruthy();
  const paths=request.mock.calls.map(call=>call[0]);expect(paths.some(path=>path==='/catalog')).toBe(false);expect(paths.filter(path=>path.startsWith('/catalog-page?')).every(path=>new URLSearchParams(path.split('?')[1]).get('limit')==='25')).toBe(true);expect(paths.some(path=>path==='/catalog-options/sku-1001')).toBe(true);
 });
 it('packaging search submits only read requests; explicit create uses freshly looked-up SKU version',async()=>{
  let lookups=0;request.mockImplementation(async(path,method)=>path.startsWith('/catalog-page?')?page([chosen]):path.startsWith('/catalog-options/')?{...chosen,version:++lookups===1?7:8}:path.startsWith('/food-specs/')?spec:method==='POST'?{}:[]);
  render(<PackagingWorkspace user={user} notify={notify}/>);fireEvent.click(screen.getByRole('button',{name:'Выбрать товар'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU1001 · Off-page product'}));await screen.findByText(/Выбрана версия 7/);fireEvent.click(screen.getByRole('button',{name:'Изменить товар'}));fireEvent.change(screen.getByRole('textbox',{name:'Товар этикетки: поиск товара'}),{target:{value:'Off-page'}});fireEvent.click(screen.getByRole('button',{name:'Найти'}));await waitFor(()=>expect(request.mock.calls.some(call=>call[0].includes('q=Off-page'))).toBe(true));expect(request.mock.calls.some(call=>call[1]==='POST')).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'Создать черновик'}));await waitFor(()=>expect(notify).toHaveBeenCalledWith('Черновик этикетки создан'));expect(request.mock.calls.find(call=>call[1]==='POST')?.[2]).toMatchObject({sku_id:'sku-1001',sku_version:8,food_version:4});expect(request.mock.calls.some(call=>call[0]==='/catalog')).toBe(false);
 });
 it('explicit selected-source refresh replaces SKU version and reloads food, never silently saves',async()=>{
  let lookupVersion=7,foodVersion=4;request.mockImplementation(async(path)=>path.startsWith('/catalog-page?')?page([chosen]):path.startsWith('/catalog-options/')?{...chosen,version:lookupVersion}:path.startsWith('/food-specs/')?{...spec,version:foodVersion,ingredients:'Facts version '+foodVersion}:[]);
  render(<FoodSpecsWorkspace user={user} notify={notify}/>);fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU1001 · Off-page product'}));await screen.findByDisplayValue('Facts version 4');lookupVersion=8;foodVersion=5;fireEvent.click(screen.getByRole('button',{name:'Обновить выбранный товар'}));await screen.findByDisplayValue('Facts version 5');expect(screen.getByText('Спецификация v5 · версия товара 8')).toBeTruthy();expect(request.mock.calls.some(call=>call[1]==='PUT'||call[1]==='POST')).toBe(false);
 });
 it('manual food refresh recovers spec-only change with same SKU version',async()=>{
  let foodVersion=4;request.mockImplementation(async(path)=>path.startsWith('/catalog-page?')?page([chosen]):path.startsWith('/catalog-options/')?chosen:path.startsWith('/food-specs/')?{...spec,version:foodVersion}:[]);render(<FoodSpecsWorkspace user={user}/>);fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU1001 · Off-page product'}));await screen.findByText('Спецификация v4 · версия товара 7');foodVersion=5;fireEvent.click(screen.getByRole('button',{name:'Обновить спецификацию'}));await screen.findByText('Спецификация v5 · версия товара 7');expect(request.mock.calls.some(call=>call[1]==='PUT')).toBe(false);
 });
 it('revoked roles clear selected food without a foreign session request',async()=>{
  const view=render(<FoodSpecsWorkspace user={user}/>);await selectOffpage();await screen.findByDisplayValue('Chosen ingredients');const count=request.mock.calls.length;view.rerender(<FoodSpecsWorkspace user={{...user,roles:['viewer'],permissions:[]}}/>);await act(async()=>{});expect(screen.getByText('Нет доступа к спецификации товара.')).toBeTruthy();expect(screen.queryByDisplayValue('Chosen ingredients')).toBeNull();expect(request).toHaveBeenCalledTimes(count);
 });
});
