import {beforeEach,describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen} from '@testing-library/react';
import {CollapsiblePanel,DisplayOptions,ExpandableList,InlineDisclosure,useDisplayPreferences} from '../ui/DisplayControls';

const defaults={metrics:true,notes:true};
function PreferencesPage(){
 const display=useDisplayPreferences('test:display',defaults);
 return <><DisplayOptions options={[{key:'metrics',label:'Показатели'},{key:'notes',label:'Пояснения'}]} values={display.values} onChange={display.setOption} onReset={display.reset}/>{display.values.metrics&&<p>Цифры дня</p>}</>;
}
beforeEach(()=>localStorage.clear());
describe('page display controls',()=>{
 it('keeps an inner editor mounted while collapsed and restores its disclosure preference',()=>{
  const first=render(<InlineDisclosure title="Параметры" count={2} storageKey="test:inner" defaultOpen><input aria-label="Порог" defaultValue="21"/></InlineDisclosure>);
  const toggle=screen.getByRole('button',{name:'Параметры 2'});
  fireEvent.change(screen.getByLabelText('Порог'),{target:{value:'35'}});
  fireEvent.click(toggle);
  const body=document.getElementById(toggle.getAttribute('aria-controls')!)!;
  expect(body.hidden).toBe(true);
  fireEvent.click(toggle);
  expect((screen.getByLabelText('Порог') as HTMLInputElement).value).toBe('35');
  fireEvent.click(toggle);first.unmount();
  render(<InlineDisclosure title="Параметры" count={2} storageKey="test:inner" defaultOpen>Сведения</InlineDisclosure>);
  expect(screen.getByRole('button',{name:'Параметры 2'}).getAttribute('aria-expanded')).toBe('false');
 });
 it('hides a block, restores the browser preference after remount and resets it',()=>{
  const first=render(<PreferencesPage/>);
  fireEvent.click(screen.getByLabelText('Показатели'));
  expect(screen.queryByText('Цифры дня')).toBeNull();
  first.unmount();render(<PreferencesPage/>);
  expect(screen.queryByText('Цифры дня')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Показать все блоки',hidden:true}));
  expect(screen.getByText('Цифры дня')).toBeTruthy();
  expect(JSON.parse(localStorage.getItem('test:display')!)).toEqual(defaults);
 });
 it('collapses a panel without discarding its form and remembers the collapsed state',()=>{
  const first=render(<CollapsiblePanel title="Список" storageKey="test:panel"><input aria-label="Черновик"/></CollapsiblePanel>);
  fireEvent.change(screen.getByLabelText('Черновик'),{target:{value:'Сохранить текст'}});
  const toggle=screen.getByRole('button',{name:'Список'});
  const body=document.getElementById(toggle.getAttribute('aria-controls')!)!;
  fireEvent.click(toggle);expect(body.hidden).toBe(true);
  fireEvent.click(toggle);expect(body.hidden).toBe(false);
  expect((screen.getByLabelText('Черновик') as HTMLInputElement).value).toBe('Сохранить текст');
  fireEvent.click(toggle);first.unmount();
  render(<CollapsiblePanel title="Список" storageKey="test:panel">Запись</CollapsiblePanel>);
  expect(screen.getByRole('button',{name:'Список'}).getAttribute('aria-expanded')).toBe('false');
 });
 it('shows the remaining list entries and can return to its compact view',()=>{
  render(<ExpandableList>{Array.from({length:8},(_,i)=><li key={i}>Запись {i+1}</li>)}</ExpandableList>);
  expect(screen.getAllByRole('listitem')).toHaveLength(5);
  fireEvent.click(screen.getByRole('button',{name:'Показать ещё 3'}));
  expect(screen.getAllByRole('listitem')).toHaveLength(8);
  fireEvent.click(screen.getByRole('button',{name:'Свернуть список'}));
  expect(screen.getAllByRole('listitem')).toHaveLength(5);
 });
 it('ignores invalid stored values',()=>{
  localStorage.setItem('test:display','{"metrics":"false","notes":false,"unknown":false}');
  render(<PreferencesPage/>);
  expect(screen.getByText('Цифры дня')).toBeTruthy();
  expect((screen.getByLabelText('Пояснения') as HTMLInputElement).checked).toBe(false);
 });
 it('keeps controls usable when the browser denies storage access',()=>{
  vi.spyOn(Storage.prototype,'getItem').mockImplementation(()=>{throw new Error('Denied');});
  vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new Error('Denied');});
  render(<PreferencesPage/>);
  fireEvent.click(screen.getByLabelText('Показатели'));
  expect(screen.queryByText('Цифры дня')).toBeNull();
 });
});
