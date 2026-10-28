import {act,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {ContextHelp} from '../ui/ContextHelp';
import {HelpSettings,HelpShortcuts,HoverHelpToggle} from '../ui/HelpPreferences';
import {ToastProvider} from '../ui/Toast';
import {HOVER_HELP_KEY,readHoverHelp,setHoverHelp} from '../lib/helpPreferences';
import {api} from '../lib/api';
vi.mock('../lib/api',()=>({api:vi.fn()}));

function mount(){
 const client=new QueryClient({defaultOptions:{queries:{retry:false,gcTime:Infinity}}});
 return render(<QueryClientProvider client={client}><ToastProvider><HelpShortcuts/><HelpSettings/><HoverHelpToggle/><div data-testid="metric" data-help-anchor><span>Выручка</span><ContextHelp help={{id:'finance-finance.0f20fe39'}}/></div><input aria-label="Название"/><textarea aria-label="Описание"/><div contentEditable role="textbox" aria-label="Заметка"/></ToastProvider></QueryClientProvider>);
}
async function tick(ms:number){await act(async()=>{await vi.advanceTimersByTimeAsync(ms)})}
function shortcut(target:Window|Element=window,extra:KeyboardEventInit={}){fireEvent.keyDown(target,{key:'h',code:'KeyH',ctrlKey:true,altKey:true,...extra})}
beforeEach(()=>{
 localStorage.clear();setHoverHelp(true);vi.useFakeTimers();
 vi.stubGlobal('PointerEvent',class extends MouseEvent{pointerType:string;constructor(type:string,init:PointerEventInit={}){super(type,init);this.pointerType=init.pointerType??'mouse'}});
 vi.mocked(api).mockResolvedValue({items:[]});
});
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals()});

describe('hover help preference',()=>{
 it('synchronizes settings and page-menu switches, persists, and keeps deliberate help available',async()=>{
  const first=mount();const toggles=screen.getAllByRole('checkbox',{name:'Подсказки при наведении'}) as HTMLInputElement[];
  expect(toggles.every(n=>n.checked)).toBe(true);fireEvent.click(toggles[0]);expect(toggles.every(n=>!n.checked)).toBe(true);
  expect(localStorage.getItem(HOVER_HELP_KEY)).toBe('off');
  fireEvent.pointerEnter(screen.getByTestId('metric'));await tick(1000);expect(screen.queryByRole('dialog')).toBeNull();expect(api).not.toHaveBeenCalled();
  const help=screen.getByRole('button',{name:'Пояснение: Валовая прибыль'});fireEvent.click(help);await tick(0);expect(screen.getByRole('dialog')).toBeTruthy();
  fireEvent.keyDown(document,{key:'Escape'});fireEvent.focus(help);expect(screen.getByRole('dialog')).toBeTruthy();
  first.unmount();mount();expect((screen.getAllByRole('checkbox')[0] as HTMLInputElement).checked).toBe(false);
 });
 it('cancels a pending hover and immediately closes an already automatic explanation',async()=>{
  mount();const block=screen.getByTestId('metric'),toggle=screen.getAllByRole('checkbox')[0];
  fireEvent.pointerEnter(block);await tick(250);fireEvent.click(toggle);await tick(1000);expect(screen.queryByRole('dialog')).toBeNull();expect(api).not.toHaveBeenCalled();
  fireEvent.click(toggle);fireEvent.pointerEnter(block);await tick(500);expect(screen.getByRole('dialog')).toBeTruthy();
  shortcut();expect(screen.queryByRole('dialog')).toBeNull();expect(readHoverHelp()).toBe(false);
 });
 it('does not dismiss an explanation explicitly pinned or opened by keyboard focus',async()=>{
  mount();const button=screen.getByRole('button',{name:'Пояснение: Валовая прибыль'});
  fireEvent.click(button);await tick(0);shortcut();expect(screen.getByRole('dialog')).toBeTruthy();
  fireEvent.keyDown(document,{key:'Escape'});shortcut();fireEvent.focus(button);expect(screen.getByRole('dialog')).toBeTruthy();shortcut();expect(screen.getByRole('dialog')).toBeTruthy();
 });
 it('toggles once using the physical H key with a Russian keyboard layout and reports the new state',()=>{
  mount();shortcut(window,{key:'р'});expect(readHoverHelp()).toBe(false);expect(screen.getByRole('status',{hidden:true}).textContent).toContain('Подсказки при наведении выключены');
  shortcut(window,{repeat:true});expect(readHoverHelp()).toBe(false);shortcut();expect(readHoverHelp()).toBe(true);
 });
 it('leaves typing, composing and already handled shortcuts alone',()=>{
  mount();for(const label of ['Название','Описание','Заметка'])shortcut(screen.getByLabelText(label));
  shortcut(window,{isComposing:true});shortcut(window,{metaKey:true});shortcut(window,{shiftKey:true});
  const handled=new KeyboardEvent('keydown',{key:'h',code:'KeyH',ctrlKey:true,altKey:true,cancelable:true});handled.preventDefault();fireEvent(window,handled);
  expect(readHoverHelp()).toBe(true);
 });
 it('synchronizes changes from another tab and handles clearing storage',async()=>{
  mount();fireEvent.pointerEnter(screen.getByTestId('metric'));await tick(500);expect(screen.getByRole('dialog')).toBeTruthy();
  localStorage.setItem(HOVER_HELP_KEY,'off');fireEvent(window,new StorageEvent('storage',{key:HOVER_HELP_KEY,newValue:'off'}));
  expect(screen.queryByRole('dialog')).toBeNull();expect((screen.getAllByRole('checkbox')[0] as HTMLInputElement).checked).toBe(false);
  localStorage.clear();fireEvent(window,new StorageEvent('storage',{key:null,newValue:null}));expect((screen.getAllByRole('checkbox')[0] as HTMLInputElement).checked).toBe(true);
 });
 it('shares the fallback across all help controls when storage is blocked',async()=>{
  vi.spyOn(Storage.prototype,'getItem').mockImplementation(()=>{throw Error('Denied')});vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw Error('Denied')});
  mount();fireEvent.click(screen.getAllByRole('checkbox')[0]);expect((screen.getAllByRole('checkbox')[1] as HTMLInputElement).checked).toBe(false);
  fireEvent.pointerEnter(screen.getByTestId('metric'));await tick(700);expect(screen.queryByRole('dialog')).toBeNull();shortcut();expect(readHoverHelp()).toBe(true);
 });
});
