import {useState,type AnchorHTMLAttributes} from 'react';
import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {focusManager,QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {NotificationBell,NotificationDrawer} from '../features/workspace/NotificationDrawer';
import type {InboxItem} from '../features/workspace/notificationInbox';
import {api} from '../lib/api';
import type {User} from '../lib/types';

const session=vi.hoisted(()=>({user:{id:'person-a',tenant_id:'tenant-a',roles:['head'],permissions:['notifications.read'],role_names:{head:'Руководитель'},demo:false} as User,hidden:[] as string[]}));
vi.mock('../features/workspace/SessionBoundary',()=>({useSession:()=>session.user}));
vi.mock('../features/workspace/ModuleVisibility',()=>({useModuleVisibility:()=>({visible:(href:string)=>!session.hidden.some(path=>href.startsWith(path))})}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('next/link',()=>({default:({onClick,...props}:AnchorHTMLAttributes<HTMLAnchorElement>)=><a {...props} onClick={event=>{event.preventDefault();onClick?.(event)}}/>}));

const AS_OF='2026-11-05T12:00:00Z';
const item=(id:string,extra:Partial<InboxItem>={}):InboxItem=>({id,kind:'task.assigned',category:'tasks',title:'Проверить поставку '+id,description:'Подготовлены документы для проверки',object_label:'Заказ поставщику №42',
 role:'buyer',role_label:'Закупщик',event_count:1,unread:true,read_at:null,resolved_at:null,created_at:'2026-11-05T10:00:00Z',last_event_at:'2026-11-05T10:00:00Z',
 href:'/tasks/'+id+'?view=work',action_label:'Открыть задачу',priority:'warning',status_label:'В работе',due_at:'2026-11-06T12:00:00Z',...extra});
let records:InboxItem[],serverTotal:number|undefined;
function response(path:string,method?:string,body?:unknown):unknown{
 if(path==='/notifications/inbox/summary')return {unread_count:serverTotal??records.filter(row=>row.unread).length};
 if(path.startsWith('/notifications/inbox?')){
  const query=new URLSearchParams(path.split('?')[1]),offset=Number(query.get('cursor')??0),category=query.get('category'),state=query.get('state');
  const filtered=records.filter(row=>(state==='all'||row.unread)&&(category==='all'||row.category===category)),end=offset+25;
  return {items:filtered.slice(offset,end).map(row=>({...row})),has_more:end<filtered.length,next_cursor:end<filtered.length?String(end):null,as_of:AS_OF};
 }
 if(path==='/notifications/inbox/read'&&method==='POST'){
  const observed=(body as {items:{id:string;seen_event_count:number}[]}).items;
  for(const row of records)if(observed.some(value=>value.id===row.id&&value.seen_event_count>=row.event_count)){row.unread=false;row.read_at=AS_OF}
  return {ok:true,unread_count:records.filter(row=>row.unread).length};
 }
 throw new Error(path);
}
function Surface({initialOpen=false}:{initialOpen?:boolean}){const [open,setOpen]=useState(initialOpen);return <><NotificationBell open={open} onClick={()=>setOpen(true)}/><NotificationDrawer open={open} onOpenChange={setOpen}/></>}
function mount(initialOpen=false){
 const cache=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0},mutations:{retry:false}}});
 const tree=<QueryClientProvider client={cache}><Surface initialOpen={initialOpen}/></QueryClientProvider>,view=render(tree);
 return {...view,cache,refresh:()=>view.rerender(<QueryClientProvider client={cache}><Surface initialOpen={initialOpen}/></QueryClientProvider>)};
}
const writes=()=>vi.mocked(api).mock.calls.filter(([path,method])=>path==='/notifications/inbox/read'&&method==='POST');
const feeds=()=>vi.mocked(api).mock.calls.filter(([path])=>path.startsWith('/notifications/inbox?'));
const summaries=()=>vi.mocked(api).mock.calls.filter(([path])=>path==='/notifications/inbox/summary');
it('labels missing task deadlines without inventing deadlines for other events',async()=>{
 records=[item('none',{due_at:null}),item('event',{category:'events',title:'Обновление команды',due_at:null,status_label:null})];
 mount(true);const label=await screen.findByText('Без срока');
 expect(label.getAttribute('datetime')).toBeNull();
 expect(screen.getAllByText('Без срока')).toHaveLength(1);
 expect(screen.getByText('Обновление команды')).toBeTruthy();
});
beforeEach(()=>{
 session.user={id:'person-a',tenant_id:'tenant-a',roles:['head'],permissions:['notifications.read'],role_names:{head:'Руководитель'},demo:false};session.hidden=[];
 records=[item('one')];serverTotal=undefined;focusManager.setFocused(true);
 vi.spyOn(document,'hasFocus').mockReturnValue(true);vi.spyOn(document,'visibilityState','get').mockReturnValue('visible');
 vi.mocked(api).mockReset().mockImplementation(async(path,method,body)=>response(path,method,body) as never);
});
afterEach(()=>{focusManager.setFocused(undefined);vi.useRealTimers()});

it('shows the true server total, capped visually, without fetching the closed feed',async()=>{
 serverTotal=143;mount();expect(await screen.findByText('99+')).toBeTruthy();
 const bell=screen.getByRole('button',{name:'Уведомления'});expect(bell.getAttribute('aria-describedby')).toBeTruthy();expect(document.getElementById(bell.getAttribute('aria-describedby')!)?.textContent).toBe('Непрочитанных: 143');
 expect(feeds()).toHaveLength(0);expect(writes()).toHaveLength(0);
});

it('groups cards by the last event day and shows exact context, role, deadline and status',async()=>{
 records=[item('today',{event_count:4}),item('yesterday',{category:'approvals',last_event_at:'2026-11-04T10:00:00Z',priority:'critical'}),item('earlier',{category:'events',last_event_at:'2026-11-01T10:00:00Z',due_at:null,status_label:null})];
 mount(true);const drawer=await screen.findByRole('dialog',{name:'Уведомления'});
 await within(drawer).findByRole('heading',{name:'Проверить поставку today'});
 for(const name of ['Сегодня','Вчера','Ранее'])expect(within(drawer).getByRole('region',{name})).toBeTruthy();
 expect(within(drawer).getAllByText('Заказ поставщику №42')).toHaveLength(3);expect(within(drawer).getAllByText('Закупщик')).toHaveLength(3);
 expect(within(drawer).getByText('Повторилось 4 раза')).toBeTruthy();expect(within(drawer).getAllByText('В работе')).toHaveLength(2);
 expect(within(drawer).getAllByText(/Срок:/)).toHaveLength(2);expect(drawer.querySelectorAll('[data-ui=notification-card]')).toHaveLength(3);
 expect(writes()).toHaveLength(0);
});

it('filters on the server, supports keyboard tabs and preserves the filter after closing',async()=>{
 records=[item('task'),item('approval',{category:'approvals'}),item('event',{category:'events'})];mount(true);
 const drawer=screen.getByRole('dialog');await within(drawer).findByText('Проверить поставку task');
 fireEvent.click(within(drawer).getByRole('button',{name:'Согласования'}));await within(drawer).findByText('Проверить поставку approval');
 expect(within(drawer).queryByText('Проверить поставку task')).toBeNull();expect(feeds().at(-1)?.[0]).toContain('category=approvals');
 const unread=within(drawer).getByRole('tab',{name:'Непрочитанные'});unread.focus();fireEvent.keyDown(unread,{key:'End'});
 await waitFor(()=>expect(within(drawer).getByRole('tab',{name:'Все'}).getAttribute('aria-selected')).toBe('true'));
 expect(document.activeElement).toBe(within(drawer).getByRole('tab',{name:'Все'}));
 fireEvent.keyDown(document.activeElement!,{key:'Home'});expect(within(drawer).getByRole('tab',{name:'Непрочитанные'}).getAttribute('tabindex')).toBe('0');
 fireEvent.keyDown(document.activeElement!,{key:'ArrowRight'});expect(document.activeElement).toBe(within(drawer).getByRole('tab',{name:'Все'}));
 fireEvent.keyDown(document.activeElement!,{key:'ArrowLeft'});expect(document.activeElement).toBe(within(drawer).getByRole('tab',{name:'Непрочитанные'}));
 fireEvent.click(within(drawer).getByRole('button',{name:'Закрыть'}));fireEvent.click(screen.getByRole('button',{name:'Уведомления'}));
 expect(within(screen.getByRole('dialog')).getByRole('button',{name:'Согласования'}).getAttribute('aria-pressed')).toBe('true');expect(writes()).toHaveLength(0);
});

it('closing by Escape leaves all read receipts unchanged and restores focus',async()=>{
 mount();const bell=screen.getByRole('button',{name:'Уведомления'});bell.focus();fireEvent.click(bell);
 const drawer=screen.getByRole('dialog');await within(drawer).findByText('Проверить поставку one');fireEvent.keyDown(document,{key:'Escape'});
 await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());expect(writes()).toHaveLength(0);expect(document.activeElement).toBe(bell);
});

it('marks only the observed personal event count and refetches authoritative read state',async()=>{
 records=[item('one',{event_count:3})];mount(true);fireEvent.click(await screen.findByRole('button',{name:'Отметить прочитанным: Проверить поставку one'}));
 await screen.findByRole('heading',{name:'Новых уведомлений пока нет'});expect(writes()[0][2]).toEqual({items:[{id:'one',seen_event_count:3}]});
 expect(records[0].unread).toBe(false);expect(screen.queryByText('1',{selector:'[data-ui=notification-badge]'})).toBeNull();
});

it('navigates to the exact backend href without waiting for a failed read request',async()=>{
 let reject:(reason:unknown)=>void=()=>{};
 vi.mocked(api).mockImplementation(async(path,method,body)=>path==='/notifications/inbox/read'?await new Promise<unknown>((_,fail)=>{reject=fail}) as never:response(path,method,body) as never);
 mount(true);const link=await screen.findByRole('link',{name:'Открыть задачу'});expect(link.getAttribute('href')).toBe('/tasks/one?view=work');fireEvent.click(link);
 await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());await waitFor(()=>expect(writes()).toHaveLength(1));
 await act(async()=>reject(Object.assign(new Error('Сервер не подтвердил отметку'),{status:503})));
 fireEvent.click(screen.getByRole('button',{name:'Уведомления'}));await screen.findByText('Сервер не подтвердил отметку');expect(await screen.findByText('Проверить поставку one')).toBeTruthy();expect(records[0].unread).toBe(true);
});

it('keeps a newer repeated event unread when it arrives during the read request',async()=>{
 let finish:(value:unknown)=>void=()=>{};
 vi.mocked(api).mockImplementation(async(path,method,body)=>path==='/notifications/inbox/read'?await new Promise<unknown>(resolve=>{finish=resolve}) as never:response(path,method,body) as never);
 mount(true);fireEvent.click(await screen.findByRole('button',{name:'Отметить прочитанным: Проверить поставку one'}));await waitFor(()=>expect(writes()).toHaveLength(1));
 records[0].event_count=2;await act(async()=>finish({ok:true,unread_count:1}));
 expect(await screen.findByText('Повторилось 2 раза')).toBeTruthy();expect(screen.getByRole('button',{name:'Отметить прочитанным: Проверить поставку one'})).toBeTruthy();expect(writes()[0][2]).toEqual({items:[{id:'one',seen_event_count:1}]});
});

it('keeps hidden and unlinked objects readable without enabling navigation',async()=>{
 session.hidden=['/tasks','/settings/notifications'];records=[item('hidden'),item('no-link',{href:null,action_label:null})];mount(true);
 await screen.findByText('Проверить поставку hidden');expect(screen.queryByRole('link',{name:'Открыть задачу'})).toBeNull();expect(screen.getByText('Модуль скрыт в настройках команды')).toBeTruthy();
 expect(screen.queryByRole('link',{name:'Настройки уведомлений'})).toBeNull();expect(screen.getByRole('button',{name:'Отметить прочитанным: Проверить поставку hidden'})).toBeTruthy();expect(writes()).toHaveLength(0);
});

it('does not show stale private cards when a refresh is denied',async()=>{
 mount(true);await screen.findByText('Проверить поставку one');const original=vi.mocked(api).getMockImplementation()!;
 vi.mocked(api).mockImplementation(async(path,method,body,options)=>{if(path.startsWith('/notifications/inbox?'))throw Object.assign(new Error('Доступ отозван'),{status:403});return original(path,method,body,options)});
 fireEvent.click(screen.getByRole('button',{name:'Обновить уведомления'}));await screen.findByText('Доступ отозван');expect(screen.queryByText('Проверить поставку one')).toBeNull();
});

it('loads bounded cursor pages and marks more than one hundred shown items in bounded batches',async()=>{
 records=Array.from({length:125},(_,index)=>item(String(index)));mount(true);await screen.findByText('Проверить поставку 0');
 for(let page=1;page<5;page++){fireEvent.click(screen.getByRole('button',{name:'Показать ещё'}));await screen.findByText('Проверить поставку '+(page*25))}
 expect(feeds().every(([path])=>path.includes('limit=25'))).toBe(true);expect(feeds().some(([path])=>path.includes('cursor=100'))).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Прочитать показанные'}));await screen.findByRole('heading',{name:'Новых уведомлений пока нет'});
 expect(writes().map(call=>(call[2] as {items:unknown[]}).items.length)).toEqual([100,25]);
});

it('preserves scroll through a background refresh and reopening',async()=>{
 const view=mount(true);await screen.findByText('Проверить поставку one');const list=document.querySelector('[data-ui=notification-list]') as HTMLDivElement;
 list.scrollTop=280;fireEvent.scroll(list);await act(async()=>{await view.cache.invalidateQueries({queryKey:['notification-inbox']})});expect(list.scrollTop).toBe(280);
 fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));fireEvent.click(screen.getByRole('button',{name:'Уведомления'}));expect((document.querySelector('[data-ui=notification-list]') as HTMLDivElement).scrollTop).toBe(280);
});

it('isolates late responses when the authenticated account changes',async()=>{
 let finish:(value:unknown)=>void=()=>{};
 vi.mocked(api).mockImplementation(async(path,method,body)=>path.startsWith('/notifications/inbox?')&&session.user.id==='person-a'?await new Promise<unknown>(resolve=>{finish=resolve}) as never:response(path,method,body) as never);
 const view=mount(true);await waitFor(()=>expect(feeds()).toHaveLength(1));
 session.user={...session.user,id:'person-b',tenant_id:'tenant-b'};records=[item('other-account')];view.refresh();await screen.findByText('Проверить поставку other-account');
 await act(async()=>finish({items:[item('old-private')],next_cursor:null,has_more:false,as_of:AS_OF}));expect(screen.queryByText('Проверить поставку old-private')).toBeNull();
});

it('polls the summary only while focused and visible, with the feed remaining closed',async()=>{
 vi.useFakeTimers();mount();await act(async()=>{await vi.advanceTimersByTimeAsync(1)});expect(summaries()).toHaveLength(1);
 await act(async()=>{await vi.advanceTimersByTimeAsync(15000)});expect(summaries()).toHaveLength(2);expect(feeds()).toHaveLength(0);
 await act(async()=>window.dispatchEvent(new Event('blur')));const before=summaries().length;
 await act(async()=>{await vi.advanceTimersByTimeAsync(30000)});expect(summaries()).toHaveLength(before);
 const visibility=vi.spyOn(document,'visibilityState','get').mockReturnValue('hidden');
 await act(async()=>window.dispatchEvent(new Event('focus')));await act(async()=>{await vi.advanceTimersByTimeAsync(30000)});expect(summaries()).toHaveLength(before);
 visibility.mockReturnValue('visible');await act(async()=>document.dispatchEvent(new Event('visibilitychange')));await act(async()=>{await vi.advanceTimersByTimeAsync(1)});expect(summaries().length).toBeGreaterThan(before);
});

it('makes no inbox request without notification read access',async()=>{
 session.user.permissions=[];render(<QueryClientProvider client={new QueryClient()}><NotificationDrawer open onOpenChange={()=>{}}/></QueryClientProvider>);
 await act(async()=>{});expect(api).not.toHaveBeenCalled();expect(screen.queryByRole('dialog')).toBeNull();
});
