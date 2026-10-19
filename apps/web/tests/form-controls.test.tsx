import {describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen} from '@testing-library/react';
import {ActionMenu,DateInput,Select} from '../ui/FormControls';

describe('form controls',()=>{
 it('Select keeps the accessible name and value',()=>{
  const onChange=vi.fn();
  render(<Select label="Статус" value="open" onChange={onChange}><option value="open">Открытые</option><option value="done">Сделанные</option></Select>);
  const select=screen.getByRole('combobox',{name:'Статус'}) as HTMLSelectElement;
  expect(select.value).toBe('open');
  fireEvent.change(select,{target:{value:'done'}});
  expect(onChange).toHaveBeenCalled();
  expect(select.parentElement?.classList.contains('fat-select')).toBe(true);
 });
 it('Select can hide its label visually but not from assistive tech',()=>{
  render(<Select label="Период" hideLabel><option>30 дней</option></Select>);
  expect(screen.getByRole('combobox',{name:'Период'})).toBeTruthy();
  expect(screen.getByText('Период').classList.contains('fat-sr')).toBe(true);
 });
 it('DateInput is a native date field with a label',()=>{
  render(<DateInput label="Срок" value="2026-10-19" onChange={()=>{}}/>);
  const input=screen.getByLabelText('Срок') as HTMLInputElement;
  expect(input.getAttribute('type')).toBe('date');
  expect(input.value).toBe('2026-10-19');
 });
 it('ActionMenu lists actions and closes after one is chosen',()=>{
  const move=vi.fn();
  render(<ActionMenu label="Переместить" items={[{key:'done',label:'Сделано',onSelect:()=>move('done')},{key:'waiting',label:'Ожидание',onSelect:()=>move('waiting'),disabled:true}]}/>);
  const details=screen.getByRole('button',{name:'Переместить'}).closest('details') as HTMLDetailsElement;
  details.open=true;
  expect((screen.getByRole('menuitem',{name:'Ожидание'}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole('menuitem',{name:'Сделано'}));
  expect(move).toHaveBeenCalledWith('done');
  expect(details.open).toBe(false);
 });
 it('ActionMenu closes on Escape',()=>{
  render(<ActionMenu label="Ещё" items={[{key:'a',label:'A',onSelect:()=>{}}]}/>);
  const details=screen.getByRole('button',{name:'Ещё'}).closest('details') as HTMLDetailsElement;
  details.open=true;
  fireEvent.keyDown(details,{key:'Escape'});
  expect(details.open).toBe(false);
 });
});
