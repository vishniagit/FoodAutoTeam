import {act,fireEvent,render,screen} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {ToastProvider,useNotice,useToast} from '../ui/Toast';

function Trigger(){const toast=useToast();return <button onClick={()=>toast({text:'Сохранено',action:{href:'/tasks',label:'Открыть'}})}>Сохранить</button>;}
beforeEach(()=>{vi.useFakeTimers();});
afterEach(()=>{vi.useRealTimers();});

it('shows a message with its action, keeps it while hovered and hides it after five seconds',()=>{
 render(<ToastProvider><Trigger/></ToastProvider>);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));
 const message=screen.getByText('Сохранено');expect(screen.getByRole('link',{name:'Открыть',hidden:true}).getAttribute('href')).toBe('/tasks');
 fireEvent.pointerEnter(message.parentElement!);act(()=>{vi.advanceTimersByTime(8000);});expect(screen.queryByText('Сохранено')).toBeTruthy();
 fireEvent.pointerLeave(message.parentElement!);act(()=>{vi.advanceTimersByTime(5000);});expect(screen.queryByText('Сохранено')).toBeNull();
});

it('keeps at most three messages and closes one on request',()=>{
 render(<ToastProvider><Trigger/></ToastProvider>);
 for(let i=0;i<4;i++)fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));
 expect(screen.getAllByText('Сохранено')).toHaveLength(3);
 fireEvent.click(screen.getAllByRole('button',{name:'Скрыть сообщение',hidden:true})[0]);
 expect(screen.getAllByText('Сохранено')).toHaveLength(2);
});

it('drops messages silently outside a provider',()=>{
 render(<Trigger/>);expect(()=>fireEvent.click(screen.getByRole('button',{name:'Сохранить'}))).not.toThrow();
});

function Saver(){const [notice,inline]=useNotice();return <><button onClick={()=>notice('Профиль сохранён')}>Сохранить</button><div data-testid="page">{inline}</div></>;}
it('sends a confirmation to the shared region inside the app and shows it inline elsewhere',()=>{
 const {unmount}=render(<ToastProvider><Saver/></ToastProvider>);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));
 expect(screen.getByText('Профиль сохранён').closest('[popover]')).toBeTruthy();expect(screen.getByTestId('page').textContent).toBe('');
 unmount();render(<Saver/>);
 fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));
 expect(screen.getByTestId('page').querySelector('[role=status]')?.textContent).toBe('Профиль сохранён');
});
