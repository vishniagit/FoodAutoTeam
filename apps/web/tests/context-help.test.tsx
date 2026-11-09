import {act,fireEvent,render,screen,within} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ContextHelp,HelpAction,HelpScope} from '../ui/ContextHelp';
import {KpiTile} from '../ui/KpiRow';
import {Dialog} from '../ui';
import {api} from '../lib/api';
import type {KnowledgeData} from '../lib/knowledge';
vi.mock('../lib/api',()=>({api:vi.fn()}));
const reference={id:'finance-finance.0f20fe39'} as const;
const article={id:'doc',code:'guide-finance',archived:false,readable:true,sections:[{key:'overview',title:'Финансы',text:'Расчёт'}]};
function provider(children:React.ReactNode){const client=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:Infinity}}});return {...render(<QueryClientProvider client={client}>{children}</QueryClientProvider>),client}}
function mount(linked=false){
 const result=provider(<HelpScope>{linked?<KpiTile label="Валовая прибыль" value="500 ₽" href="/finance" help={reference}/>:<span data-testid="block" data-help-anchor><a href="/finance">Блок</a><ContextHelp help={reference}/></span>}</HelpScope>);
 return {...result,button:screen.getByRole('button',{name:'Пояснение: Валовая прибыль'}),block:linked?screen.getByRole('article'):screen.getByTestId('block')};
}
async function tick(ms:number){await act(async()=>{await vi.advanceTimersByTimeAsync(ms)})}
beforeEach(()=>{vi.useFakeTimers();vi.stubGlobal('PointerEvent',class extends MouseEvent {pointerType:string;pointerId:number;constructor(type:string,init:PointerEventInit={}){super(type,init);this.pointerType=init.pointerType??'mouse';this.pointerId=init.pointerId??0}});vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue({items:[article]} as KnowledgeData)});
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals()});
describe('deliberate context help',()=>{
 it('never opens or loads instructions on hover, focus or a touch hold',async()=>{
  localStorage.setItem('foodautoteam:hover-help','on');const {block,button}=mount();
  fireEvent.pointerEnter(block,{pointerType:'mouse'});await tick(1000);fireEvent.focus(button);await tick(1000);
  fireEvent.pointerDown(block,{pointerType:'touch',pointerId:1});await tick(1500);fireEvent.pointerUp(window);
  expect(screen.queryByRole('dialog')).toBeNull();expect(api).not.toHaveBeenCalled();
 });
 it('opens only by button activation, stays open while working and restores focus on Escape',async()=>{
  const {button,block}=mount();fireEvent.click(button);await tick(0);expect(screen.getByRole('dialog')).toBeTruthy();
  expect(button.getAttribute('aria-expanded')).toBe('true');fireEvent.pointerLeave(block);fireEvent.pointerDown(block);await tick(500);expect(screen.getByRole('dialog')).toBeTruthy();
  fireEvent.keyDown(document,{key:'Escape'});expect(screen.queryByRole('dialog')).toBeNull();expect(document.activeElement).toBe(button);
  fireEvent.click(button);fireEvent.click(button);expect(screen.queryByRole('dialog')).toBeNull();
 });
 it('uses only the verified article and supports Shift+F1 while open',async()=>{
  const {button}=mount();fireEvent.focus(button);expect(screen.queryByRole('dialog')).toBeNull();fireEvent.click(button);await tick(0);
  const link=screen.getByRole('link',{name:/Подробнее/});expect(link.getAttribute('target')).toBe('_blank');expect(link.getAttribute('href')).toBe('/team/knowledge?doc=guide-finance#kb-overview');
  const clicked=vi.fn((event:Event)=>event.preventDefault());link.addEventListener('click',clicked);fireEvent.keyDown(document,{key:'F1',shiftKey:true});expect(clicked).toHaveBeenCalledOnce();
 });
 it('keeps card navigation independent from a touch hold',async()=>{
  const {block}=mount(true),link=within(block).getByRole('link'),navigate=vi.fn((e:Event)=>e.preventDefault());link.addEventListener('click',navigate);
  fireEvent.pointerDown(link,{pointerType:'touch',pointerId:2});await tick(1000);fireEvent.pointerUp(window);fireEvent.click(link);
  expect(screen.queryByRole('dialog')).toBeNull();expect(navigate).toHaveBeenCalledOnce();expect(block.querySelector('a button,button a')).toBeNull();
 });
 it.each([{archived:true},{readable:false},{sections:[]}])('does not create a link to an unavailable article: %o',async override=>{
  vi.mocked(api).mockResolvedValue({items:[{...article,...override}]} as KnowledgeData);const {button}=mount();fireEvent.click(button);await tick(0);expect(screen.queryByRole('link',{name:/Подробнее/})).toBeNull();
  const click=vi.spyOn(HTMLAnchorElement.prototype,'click');fireEvent.keyDown(document,{key:'F1',shiftKey:true});expect(click).not.toHaveBeenCalled();
 });
 it('keeps brief text while the shared metadata request is pending',async()=>{
  vi.mocked(api).mockImplementation(()=>new Promise(()=>{}));const {button,client}=mount();fireEvent.click(button);expect(screen.getByRole('dialog').textContent).toContain('Валовая прибыль');expect(screen.getByRole('status').textContent).toContain('Проверяем');
  fireEvent.click(button);fireEvent.click(button);await tick(0);expect(api).toHaveBeenCalledOnce();client.clear();
 });
 it('owns a single panel and switches help without remounting the working form',async()=>{
  provider(<HelpScope><input aria-label="Черновик" defaultValue="123"/><ContextHelp help={reference}/><ContextHelp help={{id:'finance-finance.b702d6de'}}/></HelpScope>);
  const input=screen.getByRole('textbox',{name:'Черновик'});fireEvent.change(input,{target:{value:'789'}});
  fireEvent.click(screen.getByRole('button',{name:'Пояснение: Валовая прибыль'}));await tick(0);
  fireEvent.click(screen.getByRole('button',{name:'Пояснение: Выручка по начислениям'}));await tick(0);
  expect(screen.getAllByRole('dialog')).toHaveLength(1);expect(screen.getByRole('dialog').textContent).toContain('Выручка по начислениям');expect(screen.getByRole('textbox',{name:'Черновик'})).toBe(input);expect((input as HTMLInputElement).value).toBe('789');
 });
});

it('keeps help inside its modal and Escape closes help before the financial form',async()=>{
 const onOpenChange=vi.fn();provider(<Dialog open onOpenChange={onOpenChange} title="Расчёт"><input aria-label="Сумма" defaultValue="12.34"/><ContextHelp help={reference}/></Dialog>);
 const input=screen.getByRole('textbox',{name:'Сумма'});fireEvent.change(input,{target:{value:'56.78'}});
 const trigger=screen.getByRole('button',{name:'Пояснение: Валовая прибыль'});fireEvent.click(trigger);await tick(0);
 const help=screen.getByRole('dialog',{name:'Валовая прибыль'}),form=screen.getByRole('dialog',{name:'Расчёт'});expect(form.contains(help)).toBe(true);
 const link=within(help).getByRole('link',{name:/Подробнее/});act(()=>link.focus());expect(document.activeElement).toBe(link);fireEvent.keyDown(document,{key:'Escape'});
 expect(screen.queryByRole('dialog',{name:'Валовая прибыль'})).toBeNull();expect(screen.getByRole('dialog',{name:'Расчёт'})).toBeTruthy();expect((input as HTMLInputElement).value).toBe('56.78');expect(onOpenChange).not.toHaveBeenCalled();expect(document.activeElement).toBe(trigger);
});

it('uses a separate fullscreen help view on small screens and preserves the working content',async()=>{
 vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
 provider(<HelpScope><input aria-label="Комментарий" defaultValue="Не сохранено"/><ContextHelp help={reference}/></HelpScope>);
 const input=screen.getByRole('textbox',{name:'Комментарий'});fireEvent.click(screen.getByRole('button',{name:'Пояснение: Валовая прибыль'}));await tick(0);
 const help=screen.getByRole('dialog');expect(help.getAttribute('aria-modal')).toBe('true');expect(input.closest('[inert]')).toBeTruthy();
 const link=within(help).getByRole('link',{name:/Подробнее/});act(()=>link.focus());fireEvent.keyDown(document,{key:'Tab'});expect(document.activeElement).toBe(within(help).getByRole('button',{name:'Закрыть пояснение'}));
 fireEvent.click(within(help).getByRole('button',{name:'Закрыть пояснение'}));expect(screen.getByRole('textbox',{name:'Комментарий'})).toBe(input);expect(input.closest('[inert]')).toBeNull();
});

it('keeps financial action and help as separate controls',async()=>{
 const action=vi.fn();provider(<HelpScope><HelpAction help={reference}><button type="button" onClick={action}>Исходные операции</button></HelpAction></HelpScope>);
 fireEvent.click(screen.getByRole('button',{name:'Пояснение: Валовая прибыль'}));await tick(0);expect(action).not.toHaveBeenCalled();
 fireEvent.keyDown(document,{key:'Escape'});fireEvent.click(screen.getByRole('button',{name:'Исходные операции'}));expect(action).toHaveBeenCalledOnce();expect(document.querySelector('button button,a button,button a')).toBeNull();
});

it('updates the displayed source and amount when the working data changes while help is open',async()=>{
 const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
 const view=(value:string)=><QueryClientProvider client={client}><HelpScope><ContextHelp help={{...reference,context:{value,unit:'money'}}}/></HelpScope></QueryClientProvider>;
 const mounted=render(view('100.01'));fireEvent.click(screen.getByRole('button',{name:'Пояснение: Валовая прибыль'}));await tick(0);expect(screen.getByRole('dialog').textContent).toContain('100,01');
 mounted.rerender(view('200.02'));expect(screen.getByRole('dialog').textContent).toContain('200,02');expect(screen.getByRole('dialog').textContent).not.toContain('100,01');
});
