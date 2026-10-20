import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {PlanningWorkspace} from '../components/PlanningWorkspace';
import {ForecastDecisionsWorkspace} from '../components/ForecastDecisionsWorkspace';
import {api} from '../lib/api';
import {type User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api);
const user:User={roles:['buyer'],permissions:['catalog.read','procurement.read','procurement.order.write'],role_names:{},demo:false};
const chosen={id:'sku-1001',code:'SKU1001',name:'Off-page product',version:7,status:'active'};
const first=Array.from({length:25},(_,index)=>({id:'sku-'+index,code:'SKU'+index,name:'Page product '+index,version:1,status:'active'}));
function page(items=first,has_more=false){return {items,has_more,next_cursor:has_more?'page-two':null,as_of:'2030-01-01T00:00:00Z'};}
beforeEach(()=>{request.mockReset();request.mockImplementation(async(path)=>path.startsWith('/catalog-page?')?page(path.includes('cursor=')?[chosen]:first,!path.includes('cursor=')):path.startsWith('/catalog-options/')?chosen:path.startsWith('/forecast-decisions-page?')||path.startsWith('/supplier-options?')?page([]):[]);});
async function select(){await screen.findByRole('button',{name:'Выбрать SKU0 · Page product 0'});fireEvent.click(screen.getByRole('button',{name:'Следующая страница товаров'}));fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU1001 · Off-page product'}));await screen.findByText(/Выбрана версия 7/);}
describe('Bounded SKU selection in procurement forecasts',()=>{
 it('planning SKU1001 selection remains outside searched page with bounded25 reads and no preview from search form',async()=>{render(<PlanningWorkspace user={user}/>);await select();fireEvent.change(screen.getByLabelText('Поиск товара для выбора'),{target:{value:'other'}});fireEvent.click(screen.getByText('Найти товары для выбора'));await screen.findByRole('button',{name:'Выбрать SKU0 · Page product 0'});expect(within(screen.getByLabelText('Выбранный товар')).getByText('SKU1001 · Off-page product')).toBeTruthy();expect(request.mock.calls.some(call=>call[1]==='POST'||call[0]==='/catalog')).toBe(false);expect(request.mock.calls.filter(call=>call[0].startsWith('/catalog-page?')).every(call=>new URLSearchParams(call[0].split('?')[1]).get('limit')==='25')).toBe(true);});
 it('saved forecast picker search never submits create; changed selected version requires explicit refresh',async()=>{let version=8;request.mockImplementation(async(path)=>path.startsWith('/catalog-page?')?page([chosen]):path.startsWith('/catalog-options/')?{...chosen,version}:path.startsWith('/forecast-decisions-page?')||path.startsWith('/supplier-options?')?page([]):[]);render(<ForecastDecisionsWorkspace user={user}/>);fireEvent.click(await screen.findByRole('button',{name:'Выбрать SKU1001 · Off-page product'}));await screen.findByText(/Выбрана версия 7/);await screen.findByText(/Текущая версия 8/);expect(screen.getByText(/версия товара 7/)).toBeTruthy();version=9;fireEvent.click(screen.getByText('Обновить выбранный товар'));await waitFor(()=>expect(screen.getByText(/версия товара 9/)).toBeTruthy());fireEvent.change(screen.getByLabelText('Поиск товара для выбора'),{target:{value:'literal%_'}});fireEvent.click(screen.getByText('Найти товары для выбора'));await waitFor(()=>expect(request.mock.calls.some(call=>call[0].includes('q=literal'))).toBe(true));expect(request.mock.calls.some(call=>call[1]==='POST'||call[0]==='/catalog')).toBe(false);});
});
