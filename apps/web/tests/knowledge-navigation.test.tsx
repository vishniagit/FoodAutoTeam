import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {Knowledge} from '../features/team/Knowledge';
import {PageOptions} from '../ui/PageTools';
import {api} from '../lib/api';
import type {KnowledgeDocument,KnowledgeData} from '../lib/knowledge';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const doc=(id:string,code:string,title:string):KnowledgeDocument=>({id,code,title,version:1,revision:1,version_id:'v1',owner:'Финансист',source_ref:'Решение',effective_from:'2026-10-01',review_on:'2027-01-01',review:'ok',archived:false,upcoming:false,access_roles:['head'],readable:true,sections:[{key:'expenses',title:'Расходы бизнеса',text:'Аренда и зарплата'},{key:'overview',title:'Итог',text:'Прибыль за период'}],updated_at:'2026-10-21T00:00:00Z',history:[]});
const finance=doc('finance-id','guide-finance','Инструкция по финансам'),other=doc('other-id','other','Другой документ');
let data:KnowledgeData;
const scroll=vi.fn();
function mount(node:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false},mutations:{retry:false}}});return {...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>),client};}
beforeEach(()=>{window.history.replaceState(null,'','/team/knowledge');window.matchMedia=vi.fn().mockReturnValue({matches:false});data={items:[other,finance],roles:{head:'Руководитель'},today:'2026-10-21',can:{write:false}};vi.mocked(api).mockReset().mockImplementation(async()=>data);Element.prototype.scrollIntoView=scroll;scroll.mockClear()});
afterEach(cleanup);

it.each(['guide-finance','finance-id'])('opens %s and focuses the requested section after loading',async link=>{
 window.history.replaceState(null,'','/team/knowledge?doc='+link+'#kb-expenses');mount(<Knowledge doc={link}/>);
 await screen.findByRole('article',{name:'Инструкция по финансам'});
 expect(screen.queryByRole('article',{name:'Другой документ'})).toBeNull();
 await waitFor(()=>expect(document.activeElement?.id).toBe('kb-expenses'));expect(scroll).toHaveBeenCalled();
 await act(async()=>{window.history.replaceState(null,'','/team/knowledge?doc='+link+'#kb-overview');window.dispatchEvent(new HashChangeEvent('hashchange'))});
 expect(document.activeElement?.id).toBe('kb-overview');
});

it.each(['missing','archived','unreadable'])('shows an explicit unavailable state for a %s document',async state=>{
 data.items=[other,{...finance,archived:state==='archived',readable:state!=='unreadable'}];mount(<Knowledge doc={state==='missing'?'absent':finance.code}/>);
 await screen.findByRole('heading',{name:'Документ недоступен'});expect(screen.queryByRole('article')).toBeNull();
 expect(vi.mocked(api).mock.calls.every(([,method])=>!method||method==='GET')).toBe(true);
});

it('follows a changed document parameter after manually selecting another document',async()=>{
 const view=mount(<Knowledge doc={finance.code}/>);await screen.findByRole('article',{name:finance.title});
 fireEvent.click(screen.getByRole('button',{name:/Другой документ/}));await screen.findByRole('article',{name:other.title});
 view.rerender(<QueryClientProvider client={view.client}><Knowledge doc={other.id}/></QueryClientProvider>);await screen.findByRole('article',{name:other.title});
 view.rerender(<QueryClientProvider client={view.client}><Knowledge doc={finance.id}/></QueryClientProvider>);await screen.findByRole('article',{name:finance.title});
});

it('focuses the document after opening a block tile',async()=>{
 window.history.replaceState(null,'','/team/knowledge?doc=guide-finance#kb-doc');mount(<Knowledge doc="guide-finance"/>);
 await waitFor(()=>expect(document.activeElement?.id).toBe('kb-doc'));
 expect(screen.getByRole('link',{name:'Все инструкции и документы'}).getAttribute('href')).toBe('/team/knowledge');
});

it('loads the instruction only after help is expanded and links the exact section',async()=>{
 const view=mount(<PageOptions path="/finance/expenses" compact onCompact={vi.fn()}/>);expect(api).not.toHaveBeenCalled();
 const help=view.container.querySelector('[data-page-popover] details') as HTMLDetailsElement;
 help.open=true;fireEvent(help,new Event('toggle'));
 const link=await screen.findByRole('link',{name:'Подробнее в инструкции блока',hidden:true});expect(link.getAttribute('href')).toBe('/team/knowledge?doc=guide-finance#kb-expenses');
});
