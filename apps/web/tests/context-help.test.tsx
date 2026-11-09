import {act,fireEvent,render,screen,within} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ContextHelp,HelpAction} from '../ui/ContextHelp';
import {KpiTile} from '../ui/KpiRow';
import {Dialog} from '../ui';
import {api} from '../lib/api';
import type {KnowledgeData} from '../lib/knowledge';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const reference={id:'finance-finance.0f20fe39'} as const;
const article={id:'doc',code:'guide-finance',archived:false,readable:true,sections:[{key:'overview',title:'Финансы',text:'Расчёт'}]};
function mount(linked=false){
 const client=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:Infinity}}});
 const result=render(<QueryClientProvider client={client}>{linked?<KpiTile label="Валовая прибыль" value="500 ₽" href="/finance" help={reference}/>:<span data-testid="block" data-help-anchor><a href="/finance">Блок</a><ContextHelp help={reference}/></span>}</QueryClientProvider>);
 return {...result,client,button:screen.getByRole('button',{name:'Пояснение: Валовая прибыль'}),block:linked?screen.getByRole('article'):screen.getByTestId('block')};
}
async function tick(ms:number){await act(async()=>{await vi.advanceTimersByTimeAsync(ms)})}
beforeEach(()=>{vi.useFakeTimers();vi.stubGlobal('PointerEvent',class extends MouseEvent {pointerType:string;pointerId:number;constructor(type:string,init:PointerEventInit={}){super(type,init);this.pointerType=init.pointerType??'mouse';this.pointerId=init.pointerId??0}});vi.mocked(api).mockResolvedValue({items:[article]} as KnowledgeData)});
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals()});
describe('context help interactions',()=>{
 it('waits 500 ms, cancels an early leave, and preserves the portal while crossing to it',async()=>{
  const {block}=mount();expect(api).not.toHaveBeenCalled();
  fireEvent.pointerEnter(block,{pointerType:'mouse'});await tick(499);expect(screen.queryByRole('dialog')).toBeNull();fireEvent.pointerLeave(block);await tick(200);expect(api).not.toHaveBeenCalled();
  fireEvent.pointerEnter(block,{pointerType:'mouse'});await tick(500);const dialog=screen.getByRole('dialog');expect(api).toHaveBeenCalledOnce();
  fireEvent.pointerLeave(block);fireEvent.pointerEnter(dialog);await tick(200);expect(screen.getByRole('dialog')).toBeTruthy();fireEvent.pointerLeave(dialog);await tick(161);expect(screen.queryByRole('dialog')).toBeNull();
 });
 it('pins on click, closes on repeat, outside pointer and Escape',async()=>{
  const {button,block}=mount();fireEvent.click(button);await tick(0);fireEvent.pointerLeave(block);await tick(200);expect(screen.getByRole('dialog')).toBeTruthy();
  fireEvent.click(button);expect(screen.queryByRole('dialog')).toBeNull();fireEvent.click(button);fireEvent.pointerDown(document.body);expect(screen.queryByRole('dialog')).toBeNull();
  fireEvent.click(button);fireEvent.keyDown(document,{key:'Escape'});expect(screen.queryByRole('dialog')).toBeNull();
 });
 it('focus shows immediately, Enter/Space click pins, and Shift+F1 uses only the verified article',async()=>{
  const {button}=mount();fireEvent.focus(button);expect(screen.getByRole('dialog')).toBeTruthy();await tick(0);
  const link=screen.getByRole('link',{name:/Подробнее/});expect(link.getAttribute('target')).toBe('_blank');expect(link.getAttribute('href')).toBe('/team/knowledge?doc=guide-finance#kb-overview');
  const clicked=vi.fn((event:Event)=>event.preventDefault());link.addEventListener('click',clicked);fireEvent.keyDown(document,{key:'F1',shiftKey:true});expect(clicked).toHaveBeenCalledOnce();
  fireEvent.click(button);fireEvent.blur(button);await tick(200);expect(screen.getByRole('dialog')).toBeTruthy();
 });
 it('uses a 600 ms touch hold, cancels movement beyond 10 px and consumes the following card click',async()=>{
  const {block}=mount(true);const link=within(block).getByRole('link'),navigate=vi.fn((e:Event)=>e.preventDefault());link.addEventListener('click',navigate);
  fireEvent.pointerDown(link,{pointerType:'touch',pointerId:1,clientX:10,clientY:10});await tick(599);expect(screen.queryByRole('dialog')).toBeNull();
  fireEvent.pointerMove(window,{pointerType:'touch',pointerId:1,clientX:21,clientY:10});await tick(100);expect(screen.queryByRole('dialog')).toBeNull();fireEvent.pointerUp(window);
  fireEvent.pointerDown(link,{pointerType:'touch',pointerId:2,clientX:10,clientY:10});await tick(600);expect(screen.getByRole('dialog')).toBeTruthy();fireEvent.pointerUp(window);fireEvent.click(link);expect(navigate).not.toHaveBeenCalled();
  fireEvent.click(link);expect(navigate).toHaveBeenCalledOnce();expect(block.querySelector('a button,button a')).toBeNull();
 });
 it.each([{archived:true},{readable:false},{sections:[]}])('does not create a link to an unavailable article: %o',async override=>{
  vi.mocked(api).mockResolvedValue({items:[{...article,...override}]} as KnowledgeData);const {button}=mount();fireEvent.click(button);await tick(0);expect(screen.queryByRole('link',{name:/Подробнее/})).toBeNull();
  const click=vi.spyOn(HTMLAnchorElement.prototype,'click');fireEvent.keyDown(globalThis.document,{key:'F1',shiftKey:true});expect(click).not.toHaveBeenCalled();
 });
 it('keeps brief text available while the single shared metadata request is pending',async()=>{
  vi.mocked(api).mockImplementation(()=>new Promise(()=>{}));const {button,client}=mount();fireEvent.click(button);expect(screen.getByRole('dialog').textContent).toContain('Валовая прибыль');expect(screen.getByRole('status').textContent).toContain('Проверяем');
  fireEvent.click(button);fireEvent.click(button);await tick(0);expect(api).toHaveBeenCalledOnce();client.clear();
 });
});

it('keeps help interactive inside a modal and Escape closes only the help window',async()=>{
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={client}><Dialog open onOpenChange={()=>{}} title="Расчёт"><ContextHelp help={reference}/></Dialog></QueryClientProvider>);
 fireEvent.click(screen.getByRole('button',{name:'Пояснение: Валовая прибыль'}));await tick(0);
 const help=screen.getByRole('dialog',{name:'Валовая прибыль'}),link=within(help).getByRole('link',{name:/Подробнее/});
 act(()=>link.focus());expect(document.activeElement).toBe(link);fireEvent.keyDown(document,{key:'Escape'});
 expect(screen.queryByRole('dialog',{name:'Валовая прибыль'})).toBeNull();expect(screen.getByRole('dialog',{name:'Расчёт'})).toBeTruthy();
});

it('allows a fresh tap immediately after a hold that did not emit a compatibility click',async()=>{
 const {block}=mount(true),link=within(block).getByRole('link'),navigate=vi.fn((event:Event)=>event.preventDefault());link.addEventListener('click',navigate);
 fireEvent.pointerDown(link,{pointerType:'touch',pointerId:1,clientX:10,clientY:10});await tick(600);fireEvent.pointerUp(window);fireEvent.keyDown(document,{key:'Escape'});
 fireEvent.pointerDown(link,{pointerType:'touch',pointerId:2,clientX:10,clientY:10});fireEvent.pointerUp(window);fireEvent.click(link);
 expect(navigate).toHaveBeenCalledOnce();
});

it('keeps a held explanation open when touch release focuses the card link',async()=>{
 const {block}=mount(),link=within(block).getByRole('link',{name:'Блок'});
 fireEvent.pointerDown(link,{pointerType:'touch',pointerId:1,clientX:10,clientY:10});await tick(600);await tick(0);
 fireEvent.pointerUp(window);act(()=>link.focus());
 expect(screen.getByRole('dialog',{name:'Валовая прибыль'})).toBeTruthy();
 const outside=document.createElement('button');document.body.append(outside);act(()=>outside.focus());
 expect(screen.queryByRole('dialog',{name:'Валовая прибыль'})).toBeNull();outside.remove();
});

it('keeps an existing financial button independent from its sibling help control',async()=>{
 const action=vi.fn(),client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={client}><HelpAction help={reference}><button type="button" onClick={action}>Исходные операции</button></HelpAction></QueryClientProvider>);
 fireEvent.click(screen.getByRole('button',{name:'Пояснение: Валовая прибыль'}));await tick(0);expect(action).not.toHaveBeenCalled();
 fireEvent.keyDown(document,{key:'Escape'});fireEvent.click(screen.getByRole('button',{name:'Исходные операции'}));expect(action).toHaveBeenCalledOnce();
 expect(document.querySelector('button button,a button,button a')).toBeNull();
});

it('uses the nearest metric when a touch hold occurs inside a larger help block',async()=>{
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 render(<QueryClientProvider client={client}><section data-help-anchor><ContextHelp help={{id:'finance-finance.b702d6de'}}/><div data-help-anchor><a href="/finance">Деталь</a><ContextHelp help={reference}/></div></section></QueryClientProvider>);
 fireEvent.pointerDown(screen.getByRole('link',{name:'Деталь'}),{pointerType:'touch',pointerId:1,clientX:10,clientY:10});await tick(600);
 expect(screen.getByRole('dialog',{name:'Валовая прибыль'})).toBeTruthy();expect(screen.queryByRole('dialog',{name:'Выручка по начислениям'})).toBeNull();fireEvent.pointerUp(window);
});
