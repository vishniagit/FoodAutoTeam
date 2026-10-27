import {useState} from 'react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {QueryClient,QueryClientProvider} from '@tanstack/react-query';
import {QuickTaskCreate} from '../features/tasks/QuickTaskCreate';
import {ToastProvider} from '../ui/Toast';
import {api} from '../lib/api';
const access=vi.hoisted(()=>({write:true}));
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../features/workspace/AppShell',()=>({useSession:()=>({roles:['buyer'],permissions:access.write?['tasks.write']:[],role_names:{buyer:'Закупщик'},demo:false})}));
function Test(){const [open,setOpen]=useState(false);return <ToastProvider><QuickTaskCreate open={open} onOpenChange={setOpen}/></ToastProvider>}
function mount(){return render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false,gcTime:0}}})}><Test/></QueryClientProvider>)}
beforeEach(()=>{access.write=true;vi.mocked(api).mockReset();vi.mocked(api).mockResolvedValue({})});
describe('global task plus',()=>{
 it('opens without a request, creates a task and confirms success',async()=>{
  mount();fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));
  expect(screen.getByRole('dialog',{name:'Создать задачу'})).toBeTruthy();expect(api).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'  Проверить склад  '}});fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Создать задачу'}));
  await waitFor(()=>expect(api).toHaveBeenCalledWith('/tasks','POST',{title:'Проверить склад',role:'buyer',priority:'normal',due_days:2,assignee_id:null}));
  await screen.findByText('Задача создана');expect(screen.queryByRole('dialog')).toBeNull();expect(screen.getByRole('link',{name:'Открыть задачи',hidden:true}).getAttribute('href')).toBe('/tasks?view=open');
 });
 it('retains the form and user input after a server error',async()=>{
  vi.mocked(api).mockRejectedValue(new Error('Не удалось сохранить'));mount();fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));
  fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'Проверить склад'}});fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Создать задачу'}));
  await screen.findByRole('alert');expect((screen.getByLabelText('Что нужно сделать') as HTMLInputElement).value).toBe('Проверить склад');expect(screen.queryByText('Задача создана')).toBeNull();
 });
 it('hides creation for users without task write access',()=>{access.write=false;mount();expect(screen.queryByRole('button',{name:'Создать задачу'})).toBeNull();expect(api).not.toHaveBeenCalled()});
 it('retains a draft when closing is cancelled and discards it only after confirmation',()=>{
  vi.spyOn(window,'confirm').mockReturnValue(false);mount();fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'Проверить новую поставку'}});fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(screen.getByLabelText('Что нужно сделать')).toHaveProperty('value','Проверить новую поставку');vi.mocked(window.confirm).mockReturnValue(true);fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(screen.queryByRole('dialog')).toBeNull();expect(api).not.toHaveBeenCalled();
 });
 it('blocks a second task after an ambiguous response and offers the registry separately',async()=>{
  vi.mocked(api).mockRejectedValue(new Error('Ответ потерян'));mount();fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'Проверить склад'}});fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Создать задачу'}));await screen.findByText(/Повторная отправка остановлена/);expect(within(screen.getByRole('dialog')).getByRole('button',{name:'Создать задачу'})).toHaveProperty('disabled',true);fireEvent.submit(screen.getByLabelText('Что нужно сделать').closest('form')!);expect(api).toHaveBeenCalledTimes(1);expect(screen.getByRole('link',{name:'проверьте список задач'})).toHaveProperty('target','_blank');
 });
 it('allows correcting a definitively rejected task without losing its text',async()=>{
  vi.mocked(api).mockRejectedValueOnce(Object.assign(new Error('Название не подходит'),{status:422})).mockResolvedValue({});mount();fireEvent.click(screen.getByRole('button',{name:'Создать задачу'}));fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'Проверить склад'}});fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Создать задачу'}));await screen.findByText('Название не подходит');fireEvent.change(screen.getByLabelText('Что нужно сделать'),{target:{value:'Проверить новый склад'}});fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Создать задачу'}));await screen.findByText('Задача создана');expect(api).toHaveBeenCalledTimes(2);
 });
});
