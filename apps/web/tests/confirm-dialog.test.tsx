import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {ConfirmProvider,useConfirm} from '../ui/Confirm';

function Ask({onAnswer}:{onAnswer:(value:boolean)=>void}){const confirm=useConfirm();return <button type="button" onClick={async()=>onAnswer(await confirm({title:'Отозвать ключ?',description:'1С больше не сможет загружать остатки.',confirmLabel:'Отозвать',danger:true}))}>Спросить</button>;}

it('asks in a themed dialog and answers with the chosen button',async()=>{
 const answer=vi.fn();render(<ConfirmProvider><Ask onAnswer={answer}/></ConfirmProvider>);
 fireEvent.click(screen.getByRole('button',{name:'Спросить'}));
 let dialog=await screen.findByRole('dialog',{name:'Отозвать ключ?'});expect(within(dialog).getByText('1С больше не сможет загружать остатки.')).toBeTruthy();
 fireEvent.click(within(dialog).getByRole('button',{name:'Отозвать'}));await waitFor(()=>expect(answer).toHaveBeenLastCalledWith(true));
 fireEvent.click(screen.getByRole('button',{name:'Спросить'}));dialog=await screen.findByRole('dialog');
 fireEvent.click(within(dialog).getByRole('button',{name:'Отмена'}));await waitFor(()=>expect(answer).toHaveBeenLastCalledWith(false));
 expect(screen.queryByRole('dialog')).toBeNull();
});

it('falls back to the browser dialog outside the shell',async()=>{
 const spy=vi.spyOn(window,'confirm').mockReturnValue(true),answer=vi.fn();render(<Ask onAnswer={answer}/>);
 fireEvent.click(screen.getByRole('button',{name:'Спросить'}));await waitFor(()=>expect(answer).toHaveBeenCalledWith(true));
 expect(spy).toHaveBeenCalledWith('Отозвать ключ?\n\n1С больше не сможет загружать остатки.');spy.mockRestore();
});
