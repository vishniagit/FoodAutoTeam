import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Specs,numberProblems,energy} from '../features/products/Specs';
import {api} from '../lib/api';
vi.mock('next/navigation',()=>({usePathname:()=>'/products/specs',useSearchParams:()=>new URLSearchParams()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['head'],permissions:['catalog.read','catalog.write'],role_names:{}})}));
vi.mock('../features/products/ProductGuide',()=>({ProductGuide:()=>null}));

vi.mock('../lib/api',()=>({api:vi.fn()}));
const item={sku_id:'a',name:'Гранола команды',code:'GRAN',category:'Завтраки',version:3,state:'unconfirmed',ingredients:'Овсяные хлопья',allergens:[],energy_kcal:'400',protein_g:'10',fat_g:'20',carbs_g:'45',net_weight_g:'500',shelf_life_days:180,storage:'В сухом месте',manufacturer_name:'Производитель',manufacturer_address:'Адрес производства',source_note:'Упаковка производителя от 18.10',facts_confirmed:true,missing:[],missing_names:[],energy_gap:null};
function mount(items:unknown[]=[item]){vi.mocked(api).mockResolvedValue({items,summary:{empty:0,partial:0,unconfirmed:items.length,complete:0},allergens:[],can:{write:true}});render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Specs/></QueryClientProvider>)}
beforeEach(()=>vi.mocked(api).mockReset());
it('rejects nonfinite, negative and overprecise numbers while accepting decimal commas and zero',()=>{
 const v={energy_kcal:'0',protein_g:'0',fat_g:'0,00',carbs_g:'10,50',net_weight_g:'0,5',shelf_life_days:'1'};expect(numberProblems(v)).toEqual({});expect(numberProblems({...v,protein_g:'-1'})).toHaveProperty('protein_g');expect(numberProblems({...v,net_weight_g:'0'})).toHaveProperty('net_weight_g');expect(numberProblems({...v,energy_kcal:'NaN'})).toHaveProperty('energy_kcal');expect(numberProblems({...v,carbs_g:'10,555'})).toHaveProperty('carbs_g');expect(numberProblems({...v,shelf_life_days:'1.5'})).toHaveProperty('shelf_life_days');expect(energy('-1','0','0')).toBeNull();
});
it('prevents an invalid save and removes confirmation after a numeric edit',async()=>{
 mount();fireEvent.click(await screen.findByRole('button',{name:'Изменить'}));fireEvent.change(screen.getByLabelText('Белки, г'),{target:{value:'-1'}});expect(screen.getByRole('button',{name:'Сохранить черновик'})).toHaveProperty('disabled',true);expect(screen.getByRole('checkbox',{name:/Подтверждаю/})).toHaveProperty('checked',false);expect(screen.getByRole('alert').textContent).toContain('Белки:');expect(vi.mocked(api).mock.calls.some(([,m])=>m==='PUT')).toBe(false);fireEvent.change(screen.getByLabelText('Белки, г'),{target:{value:'0'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/food-specs/a','PUT',expect.objectContaining({protein_g:'0',version:3,facts_confirmed:false})));
});
it('keeps unknown allergens distinct and requires an explicit absence before confirmation',async()=>{
 mount([{...item,allergens:null,facts_confirmed:false},{...item,sku_id:'b',name:'Без аллергенов',allergens:[]}]);expect(await screen.findByText('не указаны')).toBeTruthy();expect(screen.getByText('нет')).toBeTruthy();fireEvent.click(screen.getAllByRole('button',{name:'Изменить'})[0]);const confirm=screen.getByRole('checkbox',{name:/Подтверждаю/});expect(confirm).toHaveProperty('disabled',true);fireEvent.click(screen.getByRole('checkbox',{name:'Аллергенов нет'}));expect(confirm).toHaveProperty('disabled',false);fireEvent.click(confirm);fireEvent.click(screen.getByRole('button',{name:'Сохранить и подтвердить'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/food-specs/a','PUT',expect.objectContaining({allergens:[],facts_confirmed:true})));
});
it('copies facts as a draft without replacing the target weight or version',async()=>{
 mount([item,{...item,sku_id:'b',name:'Донор',version:99,net_weight_g:'100',protein_g:'7,5'}]);fireEvent.click((await screen.findAllByRole('button',{name:'Изменить'}))[0]);fireEvent.change(screen.getByRole('combobox',{name:/Скопировать с товара/}),{target:{value:'b'}});fireEvent.click(screen.getByRole('button',{name:'Скопировать'}));expect(screen.getByRole('checkbox',{name:/Подтверждаю/})).toHaveProperty('checked',false);expect(screen.getByLabelText('Вес нетто, г')).toHaveProperty('value','500');fireEvent.click(screen.getByRole('button',{name:'Сохранить черновик'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/food-specs/a','PUT',expect.objectContaining({version:3,protein_g:'7.5',net_weight_g:'500',facts_confirmed:false})));
});
