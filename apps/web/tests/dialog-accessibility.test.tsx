import {fireEvent,render,screen} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import {Dialog} from '../components/Dialog';
import {DensityContext} from '../ui/Density';
describe('Shared responsive dialogs',()=>{
 it('keeps density when a legacy editor is portalled and updates an already open editor',()=>{
  const view=render(<DensityContext.Provider value="comfortable"><Dialog title="Редактор плотности" onClose={vi.fn()}><input aria-label="Название"/></Dialog></DensityContext.Provider>);
  const dialog=screen.getByRole('dialog',{name:'Редактор плотности'});
  expect(dialog.parentElement).toHaveProperty('parentElement',document.body);
  expect(dialog.getAttribute('data-density')).toBe('comfortable');
  view.rerender(<DensityContext.Provider value="compact"><Dialog title="Редактор плотности" onClose={vi.fn()}><input aria-label="Название"/></Dialog></DensityContext.Provider>);
  expect(dialog.getAttribute('data-density')).toBe('compact');
 });
 it.each(['shell','fat-shell'])('locks %s background and restores focus and scrolling on close',(shellClass)=>{
 const host=document.createElement('div');host.className=shellClass;const opener=document.createElement('button');host.append(opener);document.body.append(host);opener.focus();const overflow=document.body.style.overflow;
 const result=render(<Dialog title="Редактор" onClose={vi.fn()}><label>Название<input/></label></Dialog>);expect(host.inert).toBe(true);expect(document.body.style.overflow).toBe('hidden');const dialog=screen.getByRole('dialog',{name:'Редактор'});expect(document.activeElement).toBe(dialog);fireEvent.keyDown(dialog,{key:'Tab',shiftKey:true});expect(document.activeElement).toBe(screen.getByRole('textbox'));
 result.unmount();expect(host.inert).toBe(false);expect(document.body.style.overflow).toBe(overflow);expect(document.activeElement).toBe(opener);host.remove();
 });
 it('does not dismiss a pending operation',()=>{
 const close=vi.fn();render(<Dialog title="Запись" busy onClose={close}><button disabled>Сохранить</button></Dialog>);fireEvent.keyDown(screen.getByRole('dialog'),{key:'Escape'});fireEvent.mouseDown(document.querySelector('.modal-backdrop')!);expect(close).not.toHaveBeenCalled();expect(screen.getByRole('button',{name:'Закрыть окно'})).toHaveProperty('disabled',true);
 });
 it('keeps parent locked until nested dialog closes',()=>{
 const shell=document.createElement('div');shell.className='shell';document.body.append(shell);
 const parent=render(<Dialog title="Карточка" onClose={vi.fn()}>Карточка</Dialog>);const child=render(<Dialog title="Исполнитель" onClose={vi.fn()}>Выбор</Dialog>);expect(screen.getByRole('dialog',{name:'Карточка',hidden:true}).inert).toBe(true);child.unmount();expect(shell.inert).toBe(true);expect(screen.getByRole('dialog',{name:'Карточка'}).inert).toBe(false);parent.unmount();expect(shell.inert).toBe(false);shell.remove();
 });
});
