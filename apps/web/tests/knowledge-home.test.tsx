import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {Knowledge} from '../features/team/Knowledge';
import {api} from '../lib/api';
import {knowledgeBlocks} from '../lib/knowledgeLinks';
import type {KnowledgeData,KnowledgeDocument} from '../lib/knowledge';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const make=(code:string):KnowledgeDocument=>({id:code+'-id',code,title:'Документ '+code,version:1,revision:1,version_id:'v',owner:'Команда',source_ref:'Регламент',effective_from:'2026-10-21',review_on:'2027-01-01',review:'ok',archived:false,upcoming:false,access_roles:['head'],readable:true,sections:[{key:'purpose',title:'Для чего',text:code==='guide-finance'?'Оплата аренды':'Порядок работы'}],updated_at:'2026-10-21',history:[]});
let data:KnowledgeData;
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><Knowledge/></QueryClientProvider>)}
beforeEach(()=>{window.history.replaceState(null,'','/team/knowledge');data={items:[...knowledgeBlocks.map(block=>make(block.code)),make('acceptance')],roles:{head:'Руководитель'},today:'2026-10-21',can:{write:false}};vi.mocked(api).mockReset().mockImplementation(async()=>data)});
afterEach(cleanup);

it('shows ten instructions in menu order and keeps other team documents below',async()=>{
 mount();const blocks=await screen.findByRole('navigation',{name:'Инструкции по блокам'});
 expect(within(blocks).getAllByRole('heading',{level:3}).map(heading=>heading.textContent)).toEqual(['Начало работы','Главная и Задачи','Товары','Новые продукты','Контент и дизайн','Продажи','Закупки и склад','Финансы','Команда','Настройки']);
 expect(within(blocks).getAllByRole('link')).toHaveLength(10);
 expect(within(blocks).getByRole('link',{name:/^Финансы/}).getAttribute('href')).toBe('/team/knowledge?doc=guide-finance#kb-doc');
 expect(screen.getByRole('link',{name:'Документ acceptance'})).toBeTruthy();expect(screen.queryByRole('article')).toBeNull();expect(screen.queryByRole('button',{name:'Новый документ'})).toBeNull();
});

it('omits archived and unreadable instructions from the tiles',async()=>{
 data.items=data.items.map(document=>({...document,archived:document.code==='guide-finance',readable:document.code!=='guide-content'}));mount();
 const blocks=await screen.findByRole('navigation',{name:'Инструкции по блокам'});expect(within(blocks).getAllByRole('link')).toHaveLength(8);expect(within(blocks).queryByRole('heading',{name:'Финансы'})).toBeNull();expect(within(blocks).queryByRole('heading',{name:'Контент и дизайн'})).toBeNull();
});

it('searches instruction contents as before and restores the tiles after clearing',async()=>{
 mount();await screen.findByRole('navigation',{name:'Инструкции по блокам'});const input=screen.getByRole('searchbox',{name:'Поиск по базе знаний'});fireEvent.change(input,{target:{value:'аренды'}});
 await screen.findByRole('article',{name:'Документ guide-finance'});expect(screen.queryByRole('navigation',{name:'Инструкции по блокам'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Очистить поиск: Поиск по базе знаний'}));await screen.findByRole('navigation',{name:'Инструкции по блокам'});
});

it('keeps the empty-state create action for an organization without documents',async()=>{
 data.items=[];data.can.write=true;mount();await screen.findByRole('heading',{name:'Документов пока нет'});expect(screen.getByRole('button',{name:'Добавить первый документ'})).toBeTruthy();
});
