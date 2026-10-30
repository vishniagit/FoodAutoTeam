import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,expect,it,vi} from 'vitest';
import {CalculationUnitCosts} from '../features/finance/CalculationUnitCosts';
import type {UnitCostFileRow} from '../features/finance/UnitCostRowEditor';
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
 expect((screen.getByRole('button',{name:'Сохранить себестоимость для 1 товаров'}) as HTMLButtonElement).disabled).toBe(true);
 expect((screen.getByLabelText('Для всей истории продаж — с 01.01.2026') as HTMLInputElement).checked).toBe(false);
 fireEvent.change(screen.getByLabelText('Действует с'),{target:{value:'2026-01-01'}});
 const submit=await screen.findByRole('button',{name:'Сохранить себестоимость для 1 товаров'});
 await waitFor(()=>expect((submit as HTMLButtonElement).disabled).toBe(false));
 fireEvent.click(submit);
 await waitFor(()=>expect(vi.mocked(api).mock.calls.some(([path])=>path.endsWith('/unit-costs'))).toBe(true));
 expect(vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/unit-costs'))?.[2]).toMatchObject({codes:['B-2'],effective_on:'2026-01-01'});
});
it('shows mapped columns, missing costs from other sheets and corrected advertising profit without publishing',async()=>{
 const review={active:2,missing:[{code:'TEA-1',name:'Чай',current:null,candidates:[{sheet:'Черновик',line:130,name:'Чай',cost:'244',conflict:false}]}],changed:[],unmatched:[],
  checks:[{kind:'ads_omitted',sheet:'Юнит',line:5,code:'A-1',message:'OZON: указанная реклама не вычтена из прибыли.',reported:'322.20',reviewed:'242.20'}],formula_errors:[],note:'Цены остаются кандидатами.'};
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({sheets:[{name:'Юнит',header_line:1,columns:{code:'B',name:'N',cost:'T'},rows}],review}),{status:200})));
 vi.mocked(api).mockImplementation(async()=>report);
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><CalculationUnitCosts write/></QueryClientProvider>);
 fireEvent.change(screen.getByLabelText('Файл XLSX или CSV'),{target:{files:[new File(['x'],'unit.xlsx')]}});
 await screen.findByText(/Выбраны колонки: код SKU/);
 const reviewArea=within(screen.getByLabelText('Сверка всей книги'));
 expect(reviewArea.getByText(/активных товаров 2/)).toBeTruthy();
 fireEvent.click(reviewArea.getByText('Товары без себестоимости: 1'));
 expect(reviewArea.getByText(/Черновик, строка 130/)).toBeTruthy();
 fireEvent.click(reviewArea.getByText('Проверка расчётов: 1 замечаний'));
 expect(reviewArea.getByText(/242,20/)).toBeTruthy();
 expect(vi.mocked(api).mock.calls.every(([path])=>path.endsWith('/preview'))).toBe(true);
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

function editableReport(body:unknown){const input=body as {rows:UnitCostFileRow[]};return {...report,items:input.rows.map(r=>({line:r.line,code:r.code,name:r.name,cost:r.cost,sku_id:'sku-'+r.code,sku_name:r.name||'Товар каталога',sku_status:'active',expected_version:1,current:'100',later:[],unit:'шт.',state:'changed',edited:!!r.correction_note||r.cost!==r.source_cost}))}}

it('edits a file row, saves a review without a date and restores the original values',async()=>{
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({sheets:[{name:'Юнит',header_line:1,columns:{},rows}]}),{status:200})));
 vi.mocked(api).mockImplementation(async(path,_method,body)=>path.endsWith('/preview')?editableReport(body):{id:'review-1',prices_confirmed:false});
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><CalculationUnitCosts write/></QueryClientProvider>);
 fireEvent.change(screen.getByLabelText('Файл XLSX или CSV'),{target:{files:[new File(['x'],'unit.xlsx')]}});
 fireEvent.click(await screen.findByRole('button',{name:'Правка строки 2'}));
 let dialog=within(screen.getByRole('dialog',{name:'Правка строки'}));
 fireEvent.change(dialog.getByLabelText('Себестоимость, ₽'),{target:{value:'125,50'}});
 fireEvent.change(dialog.getByLabelText('Комментарий к правке'),{target:{value:'Новая упаковка'}});
 fireEvent.click(dialog.getByRole('button',{name:'Применить правку'}));
 await screen.findByText('Ручная правка');
 fireEvent.click(screen.getByRole('button',{name:'Сохранить для сверки'}));
 await screen.findByText('Правки сохранены для сверки. Себестоимость в расчётах не изменилась.');
 const saved=vi.mocked(api).mock.calls.find(([path])=>path.endsWith('/review'))?.[2] as {rows:UnitCostFileRow[]};
 expect(saved.rows[0]).toMatchObject({code:'A-1',cost:'125.50',source_cost:'100',source_code:'A-1',correction_note:'Новая упаковка'});
 expect(vi.mocked(api).mock.calls.some(([path])=>path.endsWith('/unit-costs'))).toBe(false);
 fireEvent.click(screen.getByRole('button',{name:'Правка строки 2'}));dialog=within(screen.getByRole('dialog',{name:'Правка строки'}));
 fireEvent.click(dialog.getByRole('button',{name:'Вернуть из источника'}));
 await waitFor(()=>expect((vi.mocked(api).mock.calls.filter(([path])=>path.endsWith('/preview')).at(-1)?.[2] as {rows:UnitCostFileRow[]}).rows[0]).toMatchObject({cost:'100',correction_note:''}));
});

it('adds and removes a manual row without uploading Excel',async()=>{
 vi.mocked(api).mockImplementation(async(_path,_method,body)=>editableReport(body));
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><CalculationUnitCosts write/></QueryClientProvider>);
 fireEvent.click(screen.getByRole('button',{name:'Добавить товар вручную'}));
 const dialog=within(screen.getByRole('dialog',{name:'Добавить товар вручную'}));
 expect((dialog.getByRole('button',{name:'Применить правку'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.change(dialog.getByLabelText('Код SKU'),{target:{value:'A-1'}});
 fireEvent.change(dialog.getByLabelText('Себестоимость, ₽'),{target:{value:'150'}});
 fireEvent.click(dialog.getByRole('button',{name:'Применить правку'}));
 fireEvent.click(await screen.findByRole('button',{name:'Правка строки 1'}));
 fireEvent.click(within(screen.getByRole('dialog',{name:'Правка строки'})).getByRole('button',{name:'Убрать строку из загрузки'}));
 expect(screen.getByText('В загрузке нет строк. Добавьте товар вручную или загрузите файл.')).toBeTruthy();
 expect(vi.mocked(api).mock.calls.every(([path])=>path.endsWith('/preview'))).toBe(true);
});

it('retries an uncertain review using the same frozen rows',async()=>{
 let writes=0;
 vi.stubGlobal('fetch',vi.fn(async()=>new Response(JSON.stringify({sheets:[{name:'Юнит',header_line:1,columns:{},rows}]}),{status:200})));
 vi.mocked(api).mockImplementation(async(path,_method,body)=>{if(path.endsWith('/preview'))return editableReport(body);if(++writes===1)throw Object.assign(new Error('Временная ошибка связи'),{status:503});return {id:'review-1'}});
 render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><CalculationUnitCosts write/></QueryClientProvider>);
 fireEvent.change(screen.getByLabelText('Файл XLSX или CSV'),{target:{files:[new File(['x'],'unit.xlsx')]}});
 await screen.findByRole('button',{name:'Правка строки 2'});fireEvent.click(screen.getByRole('button',{name:'Сохранить для сверки'}));
 const retry=await screen.findByRole('button',{name:'Повторить сохранение для сверки'});
 expect((screen.getByRole('button',{name:'Правка строки 2'}) as HTMLButtonElement).disabled).toBe(true);
 fireEvent.click(retry);await screen.findByText('Правки сохранены для сверки. Себестоимость в расчётах не изменилась.');
 const calls=vi.mocked(api).mock.calls.filter(([path])=>path.endsWith('/review'));
 expect(calls).toHaveLength(2);expect(calls[0][2]).toEqual(calls[1][2]);
});
