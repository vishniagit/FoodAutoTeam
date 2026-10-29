import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,expect,it,vi} from 'vitest';
import {CalculationUnitCosts} from '../features/finance/CalculationUnitCosts';
import {api} from '../lib/api';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const rows=[{line:2,code:'A-1',name:'Апельсин',status:'',cost:'100',source_cost:'100'},{line:3,code:'B-2',name:'Вишня',status:'',cost:'120',source_cost:'120'},{line:4,code:'X-9',name:'Неизвестный',status:'',cost:'90',source_cost:'90'}];
const item=(line:number,code:string,name:string,state:string,current:string|null)=>({line,code,name,cost:rows.find(r=>r.code===code)!.cost,sku_id:state==='unmatched'?null:'sku-'+code,sku_name:state==='unmatched'?null:name,sku_status:'active',expected_version:1,current,later:[],unit:'шт.',state});
const report={effective_on:'2026-01-01',history_start:'2026-01-01',today:'2026-10-29',fingerprint:'f',summary:{new:1,changed:1,unmatched:1},items:[item(2,'A-1','Апельсин','new',null),item(3,'B-2','Вишня','changed','100'),item(4,'X-9','Неизвестный','unmatched',null)]};
afterEach(()=>{vi.unstubAllGlobals();vi.mocked(api).mockReset()});

it('keeps the row checkbox while it is toggled and saves only the rows left checked',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({sheets:[{name:'Юнит',header_line:1,columns:{},rows}]}),{status:200})));
 vi.mocked(api).mockImplementation(async(path)=>path.endsWith('/preview')?report:{applied:1,effective_on:'2026-01-01',unchanged:false});
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><CalculationUnitCosts write/></QueryClientProvider>);
 fireEvent.change(screen.getByLabelText('Файл XLSX или CSV'),{target:{files:[new File(['x'],'unit.xlsx')]}});
 const table=within(await screen.findByRole('region',{name:'Себестоимость из файла'}));
 expect(table.getAllByRole('row')).toHaveLength(3);expect(table.getByText(/\+20/)).toBeTruthy();
 const box=table.getByLabelText('Сохранить себестоимость A-1') as HTMLInputElement;fireEvent.click(box);
 expect(table.getByLabelText('Сохранить себестоимость A-1')).toBe(box);expect(box.checked).toBe(false);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить себестоимость для 1 товаров'}));
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.endsWith('/unit-costs'))).toBe(true));
 expect(vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/unit-costs'))?.[2]).toMatchObject({codes:['B-2'],effective_on:'2026-01-01'});
});
it('shows rows that need attention and an empty message inside the table',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({sheets:[{name:'Юнит',header_line:1,columns:{},rows}]}),{status:200})));
 vi.mocked(api).mockImplementation(async()=>({...report,items:report.items.filter(i=>i.state==='unmatched')}));
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><CalculationUnitCosts write/></QueryClientProvider>);
 fireEvent.change(screen.getByLabelText('Файл XLSX или CSV'),{target:{files:[new File(['x'],'unit.xlsx')]}});
 const table=within(await screen.findByRole('region',{name:'Себестоимость из файла'}));
 expect(table.getByText('Нет новых или изменённых цен: себестоимость уже совпадает с файлом.')).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Показать'),{target:{value:'attention'}});
 expect(table.getByText('Товар не найден')).toBeTruthy();expect(table.getByText(/Сверьте код в каталоге/)).toBeTruthy();expect(table.queryByRole('checkbox')).toBeNull();
});
