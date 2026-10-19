import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {beforeEach,expect,it,vi} from 'vitest';
import {Attributes,parse} from '../features/products/Attributes';
import {api} from '../lib/api';
vi.mock('next/navigation',()=>({usePathname:()=>'/products/attributes',useSearchParams:()=>new URLSearchParams()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['buyer'],permissions:['catalog.read','catalog.write'],role_names:{}})}));
vi.mock('../features/products/ProductGuide',()=>({ProductGuide:()=>null}));

vi.mock('../lib/api',()=>({api:vi.fn()}));
const value={value:0,version:2,source_kind:'manual',source:'Вручную',source_ref:'Письмо поставщика',effective_on:'2026-10-18',stale:true};
const keys=[{key:'days',label:'Подготовка, дней',type:'integer',owner_role:'buyer',min:0,max:365,may_write:true},{key:'fragile',label:'Бережное обращение',type:'boolean',owner_role:'logistician',min:null,max:null,may_write:false},{key:'visual',label:'Для дизайнера',type:'text',owner_role:'designer',min:null,max:null,may_write:false}];
function mount(){vi.mocked(api).mockResolvedValue({items:[{sku_id:'a',sku_version:7,name:'Гранола команды',code:'GRAN',category:'Завтраки',state:'stale',filled:2,stale:['days'],values:{days:value,fragile:{...value,value:false,stale:false}}}],summary:{stale:1,filled:0,empty:0},keys,sources:[{code:'manual',label:'Вручную'}]});render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}})}><Attributes/></QueryClientProvider>)}
beforeEach(()=>vi.mocked(api).mockReset());
it('distinguishes explicit false from no choice and rejects oversized integers',()=>{const k={type:'boolean' as const,min:null,max:null};expect(parse(k,'no')).toEqual({value:false});expect(parse(k,'')).toHaveProperty('error');expect(parse({type:'integer',min:0,max:null},'9007199254740993')).toHaveProperty('error')});
it('groups roles and preserves zero and false while disabling another owner fields',async()=>{mount();fireEvent.click(await screen.findByRole('button',{name:'Изменить'}));expect(screen.getByRole('group',{name:'Закупщик'})).toBeTruthy();expect(screen.getByRole('group',{name:'Логист'})).toBeTruthy();expect(screen.getByRole('group',{name:'Дизайнер'})).toBeTruthy();expect(screen.getByLabelText('Подготовка, дней')).toHaveProperty('value','0');expect(screen.getByLabelText('Бережное обращение')).toHaveProperty('value','no');expect(screen.getByLabelText('Бережное обращение')).toHaveProperty('disabled',true);expect(screen.getByLabelText('Для дизайнера')).toHaveProperty('disabled',true);expect(screen.getByText(/Заполняет: дизайнер/)).toBeTruthy()});
it('confirms the unchanged stale zero with its original field and SKU versions',async()=>{mount();fireEvent.click(await screen.findByRole('button',{name:'Изменить'}));fireEvent.click(screen.getByRole('checkbox',{name:'Сверено — значение верное'}));fireEvent.change(screen.getByLabelText('Документ или основание'),{target:{value:'Письмо поставщика от 18.10'}});fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await waitFor(()=>expect(api).toHaveBeenCalledWith('/sku-attributes/a/attributes','PUT',{items:[expect.objectContaining({key:'days',version:2,sku_version:7,value:0,owner_role:'buyer',idempotency_key:expect.any(String)})]}))});
