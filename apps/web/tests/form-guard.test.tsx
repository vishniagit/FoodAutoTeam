import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {useState} from 'react';
import Link from 'next/link';
import {CancelChanges,GuardedDialog,GuardedForm} from '../ui/FormGuard';
import {useRequestIdentity} from '../lib/useRequestIdentity';

function Editor({save=async()=>{},unsafe=false,busy=false,error=null,clean=false}:{save?:(value:string)=>Promise<unknown>;unsafe?:boolean;busy?:boolean;error?:Error|null;clean?:boolean}){
 const [open,setOpen]=useState(true),[value,setValue]=useState('Исходный текст');
 return <><button onClick={()=>setOpen(true)}>Открыть</button><GuardedDialog open={open} onOpenChange={setOpen} title="Редактор">
  <GuardedForm draft={value} busy={busy} error={error} unsafeCreate={unsafe} clean={clean} reviewHref="/team/knowledge?doc=test" onSubmit={()=>save(value)}>
   <label>Текст<input value={value} onChange={e=>setValue(e.target.value)}/></label><button type="submit">Сохранить</button><CancelChanges onCancel={()=>setOpen(false)}/>
  </GuardedForm>
 </GuardedDialog></>;
}
beforeEach(()=>{vi.spyOn(window,'confirm').mockReturnValue(false)});
it('closes an unchanged editor without a confirmation',()=>{
 render(<Editor/>);fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(screen.queryByRole('dialog')).toBeNull();expect(window.confirm).not.toHaveBeenCalled();
});
it.each(['Закрыть','Отмена'])('keeps a changed draft when %s is cancelled, and closes after confirmation',button=>{
 render(<Editor/>);fireEvent.change(screen.getByLabelText('Текст'),{target:{value:'Несохранённый текст'}});fireEvent.click(screen.getByRole('button',{name:button}));expect((screen.getByLabelText('Текст') as HTMLInputElement).value).toBe('Несохранённый текст');
 vi.mocked(window.confirm).mockReturnValue(true);fireEvent.click(screen.getByRole('button',{name:button}));expect(screen.queryByRole('dialog')).toBeNull();
});
it('does not warn when the draft is restored to its initial value',()=>{
 render(<Editor/>);fireEvent.change(screen.getByLabelText('Текст'),{target:{value:'Изменено'}});fireEvent.change(screen.getByLabelText('Текст'),{target:{value:'Исходный текст'}});fireEvent.click(screen.getByRole('button',{name:'Отмена'}));expect(window.confirm).not.toHaveBeenCalled();expect(screen.queryByRole('dialog')).toBeNull();
});
it('locks fields, close and repeated submissions synchronously until the request settles',async()=>{
 let release!:()=>void;const save=vi.fn(()=>new Promise<void>(resolve=>{release=resolve}));render(<Editor save={save}/>);
 const input=screen.getByLabelText('Текст'),form=input.closest('form')!;fireEvent.submit(form);fireEvent.submit(form);expect(save).toHaveBeenCalledTimes(1);expect((input.closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));fireEvent.click(screen.getByRole('button',{name:'Отмена'}));expect(screen.getByRole('dialog')).toBeTruthy();expect(window.confirm).not.toHaveBeenCalled();
 await act(async()=>release());await waitFor(()=>expect((input.closest('fieldset') as HTMLFieldSetElement).disabled).toBe(false));
});
it('guards unload and cancels browser Back or programmatic navigation without losing the draft',()=>{
 const navigation=new EventTarget();Object.defineProperty(window,'navigation',{configurable:true,value:navigation});
 const view=render(<Editor/>);fireEvent.change(screen.getByLabelText('Текст'),{target:{value:'Мои правки'}});
 const unload=new Event('beforeunload',{cancelable:true});window.dispatchEvent(unload);expect(unload.defaultPrevented).toBe(true);
 const back=new Event('navigate',{cancelable:true});Object.defineProperty(back,'destination',{value:{sameDocument:true,url:'https://test.invalid/tasks'}});navigation.dispatchEvent(back);expect(back.defaultPrevented).toBe(true);expect(screen.getByLabelText('Текст')).toHaveProperty('value','Мои правки');
 view.unmount();const after=new Event('beforeunload',{cancelable:true});window.dispatchEvent(after);expect(after.defaultPrevented).toBe(false);Reflect.deleteProperty(window,'navigation');
});
it('keeps conflict drafts and offers a separate view without replacing the editor',()=>{
 const view=render(<Editor/>);fireEvent.change(screen.getByLabelText('Текст'),{target:{value:'Мой вариант'}});view.rerender(<Editor error={Object.assign(new Error('Версия изменилась'),{status:409})}/>);
 expect(screen.getByLabelText('Текст')).toHaveProperty('value','Мой вариант');expect(screen.getByRole('link',{name:'Просмотреть актуальные данные'})).toHaveProperty('target','_blank');expect(screen.getByRole('link',{name:'Просмотреть актуальные данные'}).getAttribute('href')).toBe('/team/knowledge?doc=test');
});
it('cancels links before the client router runs even when Navigation API exists, and confirms once',()=>{
 const navigation=new EventTarget();Object.defineProperty(window,'navigation',{configurable:true,value:navigation});
 const route=vi.fn((event:React.MouseEvent)=>event.preventDefault());
 function Inline(){const [value,setValue]=useState('');return <><GuardedForm draft={value} busy={false} onSubmit={()=>{}}><input aria-label="Черновик" value={value} onChange={event=>setValue(event.target.value)}/></GuardedForm><Link href="/tasks" onClick={route}>Перейти к задачам</Link></>}
 const view=render(<Inline/>);
 try{
  fireEvent.change(screen.getByLabelText('Черновик'),{target:{value:'Не потерять'}});const link=screen.getByRole('link',{name:'Перейти к задачам'});
  fireEvent.click(link);expect(route).not.toHaveBeenCalled();expect(screen.getByLabelText('Черновик')).toHaveProperty('value','Не потерять');
  vi.mocked(window.confirm).mockReturnValue(true);fireEvent.click(link);expect(route).toHaveBeenCalledOnce();
  const transition=new Event('navigate',{cancelable:true});Object.defineProperty(transition,'destination',{value:{sameDocument:true,url:(link as HTMLAnchorElement).href}});navigation.dispatchEvent(transition);
  expect(transition.defaultPrevented).toBe(false);expect(window.confirm).toHaveBeenCalledTimes(2);
 }finally{view.unmount();Reflect.deleteProperty(window,'navigation')}
});
it('blocks a second create after an ambiguous response, including attempts with a changed draft',async()=>{
 function Create(){const [error,setError]=useState<Error|null>(null);return <Editor unsafe error={error} save={async()=>{setError(new Error('Ответ потерян'))}}/>}
 render(<Create/>);fireEvent.click(screen.getByRole('button',{name:'Сохранить'}));await screen.findByText(/Повторная отправка остановлена/);expect((screen.getByLabelText('Текст').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(screen.getByRole('dialog')).toBeTruthy();expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('Результат сохранения неизвестен'));
});
it('allows correcting a definitively rejected create without clearing inputs',()=>{
 render(<Editor unsafe error={Object.assign(new Error('Неверные данные'),{status:422})}/>);expect((screen.getByLabelText('Текст').closest('fieldset') as HTMLFieldSetElement).disabled).toBe(false);expect(screen.queryByText(/Повторная отправка остановлена/)).toBeNull();
});
it('does not retain a dirty warning after a successfully saved inline calculation',()=>{
 const view=render(<Editor/>);fireEvent.change(screen.getByLabelText('Текст'),{target:{value:'Сохранено'}});view.rerender(<Editor clean/>);fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));expect(window.confirm).not.toHaveBeenCalled();expect(screen.queryByRole('dialog')).toBeNull();
});
it('reuses identities for the complete unchanged payload and separates decisions or corrections',()=>{
 const sent:Record<string,unknown>[]=[];
 function Requests(){const identity=useRequestIdentity();return <div>{['Принять','Повторить','Исправить','Вернуться'].map((label,i)=><button key={label} onClick={()=>sent.push(identity({amount:i===2?'20':'10',decision:'accept'},'request_id'))}>{label}</button>)}<button onClick={()=>sent.push(identity({amount:'10',decision:'mismatch'},'request_id'))}>Расхождение</button></div>}
 render(<Requests/>);for(const name of ['Принять','Повторить','Исправить','Вернуться','Расхождение'])fireEvent.click(screen.getByRole('button',{name}));
 expect(sent[0].request_id).toBe(sent[1].request_id);expect(sent[0].request_id).toBe(sent[3].request_id);expect(new Set(sent.map(x=>x.request_id)).size).toBe(3);expect(sent[0]).toMatchObject({amount:'10',decision:'accept'});
});
it('a read-only dialog does not inherit a closed editor guard',()=>{
 function Switch(){const [open,setOpen]=useState(true),[edit,setEdit]=useState(true);return <GuardedDialog open={open} onOpenChange={setOpen} title="Окно">{edit?<><GuardedForm draft="test" busy={false} onSubmit={()=>{}}><input aria-label="Поле"/></GuardedForm><button onClick={()=>setEdit(false)}>История</button></>:<p>Только чтение</p>}</GuardedDialog>}
 render(<Switch/>);fireEvent.click(screen.getByRole('button',{name:'История'}));fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Закрыть'}));expect(screen.queryByRole('dialog')).toBeNull();
});
it('returns keyboard focus to the button that opened a controlled dialog',async()=>{
 function Open(){const [open,setOpen]=useState(false);return <><button onClick={()=>setOpen(true)}>Открыть запись</button><GuardedDialog open={open} onOpenChange={setOpen} title="Данные"><input aria-label="Данные"/></GuardedDialog></>}
 render(<Open/>);const opener=screen.getByRole('button',{name:'Открыть запись'});opener.focus();fireEvent.click(opener);await screen.findByRole('dialog');fireEvent.click(screen.getByRole('button',{name:'Закрыть'}));await waitFor(()=>expect(document.activeElement).toBe(opener));
});
