import {fireEvent,render,screen,within} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {api} from '../lib/api';
import {ProcurementParameters} from '../features/supply/ProcurementParameters';
import {WbOperationsTable} from '../features/finance/WbFinanceTables';
import type {ParameterRow} from '../features/supply/procurementParameters';
import type {WbOperation,WbOverview} from '../features/finance/wbFinance';
import fixture from './fixtures/wb-finance.json';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const blank={version:1,supplier_id:null,unit_price:null,production_days:null,delivery_days:null,moq:null,pack_units:null,shelf_life_days:null,safety_days:null,source_ref:null,effective_on:null};
const items:ParameterRow[]=[{...blank,sku_id:'a',code:'SKU-A',name:'Чай'},{...blank,sku_id:'b',code:'SKU-B',name:'Кофе'}];
const show=(ui:React.ReactNode)=>render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}>{ui}</QueryClientProvider>);

it('keeps focus in a procurement parameter while typing in the table',async()=>{
 vi.mocked(api).mockImplementation(async(path:string)=>path==='/v2/supply/parameters'?{items,suppliers:[{id:'s1',name:'Поставщик'}],today:'2026-10-29',can_write:true}:path.includes('suggestions')?{items:[],note:''}:{items:[],summary:{mismatch:0,unknown:0},note:''});
 show(<ProcurementParameters/>);
 const input=await screen.findByLabelText('MOQ, шт. SKU-A') as HTMLInputElement;input.focus();
 fireEvent.change(input,{target:{value:'1'}});fireEvent.change(screen.getByLabelText('MOQ, шт. SKU-A'),{target:{value:'12'}});
 expect(screen.getByLabelText('MOQ, шт. SKU-A')).toBe(input);expect(document.activeElement).toBe(input);expect(input.value).toBe('12');
 expect(screen.getByRole('button',{name:'Сохранить 1 изменений'})).toBeTruthy();
});

const op=(key:string,day:string,revenue:string):WbOperation=>({key,id:key,day,report_key:'r',report_id:'101',account:'Кабинет',sku_id:null,code:'C-'+key,name:'Товар '+key,external_sku:'',operation:'Продажа',document:'',quantity:1,revenue,payout:revenue,components:{},transport_reference:'0'});
vi.mock('@tanstack/react-query',async original=>{const real=await original<typeof import('@tanstack/react-query')>();return {...real,useQuery:vi.fn((options:{queryKey:string[]})=>options.queryKey[0]==='wb-finance-operations'?{data:{ready:true,currency:'RUB',total:120,offset:0,limit:50,has_more:true,items:[op('x','2026-10-02','10'),op('y','2026-10-01','500')]},isPending:false,error:null,refetch:vi.fn()}:real.useQuery(options as never))};});

it('shows a server page of WB operations in the server order without header sorting',()=>{
 show(<WbOperationsTable data={{...(fixture as WbOverview),ready:true}} params=""/>);
 const table=screen.getByRole('region',{name:'Операции финансов WB'});
 expect(table.querySelectorAll('thead .fat-sort-button')).toHaveLength(0);
 expect(within(table).getAllByText(/^Товар [xy]$/).map(n=>n.textContent)).toEqual(['Товар x','Товар y']);
 expect(screen.getByText('1–50 из 120')).toBeTruthy();
});
