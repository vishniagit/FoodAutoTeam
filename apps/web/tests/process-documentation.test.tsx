import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {ProcessDocumentationPreview} from '../components/ProcessDocumentationPreview';
import {ProcessMapsWorkspace} from '../components/ProcessMapsWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const request=vi.mocked(api);
const member=():User=>({roles:['buyer'],permissions:['tasks.read'],role_names:{buyer:'Закупщик'},demo:false});
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
function document(number=1,count=1,name='Сохранённый шаг'){
 return {map_id:'map',version_id:`version-${number}`,number,source_sha256:'a'.repeat(64),document_hash:'b'.repeat(64),created_at:'2030-01-07T09:00:00+00:00',status:'draft',executable:false,company_accepted:false,
  traceability:Array.from({length:count},(_,i)=>({node_id:`step-${i}`,name:i===0?name:`Шаг ${i+1}`,kind:'manualTask',lanes:[{id:'lane',name:'Дорожка'}],raci:{R:i===0?[]:['buyer'],A:[],C:[],I:[]},task_type_code:'sample_evaluation',prompt_family_id:'family',prompt_family_version:3,immutable_prompt_version_id:null})),issues:[{code:'lane_role_unmapped',id:'lane'}],flows:[]};
}
beforeEach(()=>request.mockReset());

describe('Сохранённое описание процесса',()=>{
 it('читает только по кнопке и предлагает same-origin Markdown без автоматической генерации',async()=>{
  request.mockResolvedValue(document());render(<ProcessDocumentationPreview user={member()} identity="map" number={1}/>);
  expect(request).not.toHaveBeenCalled();expect(screen.queryByRole('link')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Показать описание версии'}));
  expect(await screen.findByText('Сохранённый шаг')).toBeTruthy();expect(request).toHaveBeenCalledWith('/process-documentation/map/versions/1');
  const link=screen.getByRole('link',{name:'Скачать черновик Markdown'});
  expect(link.getAttribute('href')).toBe('/api/process-documentation/map/versions/1/markdown');
  expect(request.mock.calls).toHaveLength(1);expect(request.mock.calls.every(call=>call[1]===undefined)).toBe(true);
  expect(screen.getByText('Не назначен')).toBeTruthy();expect(screen.getByText('Не назначены')).toBeTruthy();
  expect(screen.getByText('family · версия семейства 3')).toBeTruthy();
  expect(screen.getByText(/не являются ID неизменяемой версии/)).toBeTruthy();
 });
 it('отображает исходные HTML и ссылки как текст без опасных элементов',async()=>{
  const label='<img src=x onerror=alert(1)> [go](https://evil.test)';request.mockResolvedValue(document(1,1,label));
  const view=render(<ProcessDocumentationPreview user={member()} identity="map" number={1}/>);
  fireEvent.click(screen.getByRole('button',{name:'Показать описание версии'}));
  expect(await screen.findByText(label)).toBeTruthy();expect(view.container.querySelector('img')).toBeNull();
  expect(view.container.querySelector('a[href="https://evil.test"]')).toBeNull();
 });
 it('показывает максимум25 шагов и листает только локальный frozen документ',async()=>{
  request.mockResolvedValue(document(1,26));render(<ProcessDocumentationPreview user={member()} identity="map" number={1}/>);
  fireEvent.click(screen.getByRole('button',{name:'Показать описание версии'}));await screen.findByText('Сохранённый шаг');
  expect(screen.queryByText('Шаг 26')).toBeNull();expect(screen.getByText('Шаги 1–25 из 26')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Следующие шаги'}));expect(screen.getByText('Шаг 26')).toBeTruthy();
  expect(screen.queryByText('Сохранённый шаг')).toBeNull();expect(request).toHaveBeenCalledTimes(1);
 });
 it('очищает документ и ссылку при смене карты/версии без GET на mount',async()=>{
  request.mockResolvedValue(document());const user=member();const view=render(<ProcessDocumentationPreview user={user} identity="map" number={1}/>);
  fireEvent.click(screen.getByRole('button',{name:'Показать описание версии'}));await screen.findByText('Сохранённый шаг');
  view.rerender(<ProcessDocumentationPreview user={user} identity="other" number={2}/>);
  expect(screen.queryByText('Сохранённый шаг')).toBeNull();expect(screen.queryByRole('link')).toBeNull();expect(request).toHaveBeenCalledTimes(1);
 });
 it('игнорирует поздний ответ предыдущего пользователя с теми же ролями',async()=>{
  const pending=deferred<ReturnType<typeof document>>();request.mockReturnValue(pending.promise);
  const view=render(<ProcessDocumentationPreview user={member()} identity="map" number={1}/>);
  fireEvent.click(screen.getByRole('button',{name:'Показать описание версии'}));
  view.rerender(<ProcessDocumentationPreview user={member()} identity="map" number={1}/>);
  await act(async()=>pending.resolve(document(1,1,'ЧУЖОЙ ШАГ')));
  expect(screen.queryByText('ЧУЖОЙ ШАГ')).toBeNull();expect(screen.queryByRole('link')).toBeNull();
 });
 it('проверяет permission и скрывает прежние данные при отзыве в том же объекте',async()=>{
  const user=member();request.mockResolvedValue(document());const view=render(<ProcessDocumentationPreview user={user} identity="map" number={1}/>);
  fireEvent.click(screen.getByRole('button',{name:'Показать описание версии'}));await screen.findByText('Сохранённый шаг');
  user.permissions=[];view.rerender(<ProcessDocumentationPreview user={user} identity="map" number={1}/>);
  expect(screen.getByText('Нет доступа к описанию процесса.')).toBeTruthy();expect(screen.queryByRole('link')).toBeNull();expect(request).toHaveBeenCalledTimes(1);
 });
 it('отклоняет ответ другой версии и даёт ручной повтор ошибки без POST',async()=>{
  request.mockResolvedValueOnce(document(2)).mockResolvedValueOnce(document());render(<ProcessDocumentationPreview user={member()} identity="map" number={1}/>);
  fireEvent.click(screen.getByRole('button',{name:'Показать описание версии'}));expect(await screen.findByRole('alert')).toHaveProperty('textContent','Получена другая версия процесса. Повторите просмотр.');
  expect(screen.queryByRole('link')).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Показать описание версии'}));
  expect(await screen.findByText('Сохранённый шаг')).toBeTruthy();
 });
 it('MapsWorkspace передаёт выбранный frozen number вместо mutable CAS current',async()=>{
  const source=(number:number)=>({number,source_sha256:'a'.repeat(64),source_note:'Synthetic',created_at:'2030-01-07T09:00:00Z',normalized:{processes:[],nodes:[],edges:[],lanes:[],issues:[]},lane_roles:{},mappings:[]});
  request.mockImplementation(path=>Promise.resolve(path==='/process-maps'?{items:[{id:'map',title:'Карта',version:8,current_version:2}]}:path==='/process-maps/map'?{map:{id:'map',title:'Карта',version:8,current_version:2},version:source(2)}:typeof path==='string'&&path.startsWith('/process-documentation')?document(1):source(typeof path==='string'&&path.endsWith('/1')?1:2)));
  render(<ProcessMapsWorkspace user={member()}/>);
  fireEvent.change(await screen.findByRole('combobox',{name:'Карта процесса'}),{target:{value:'map'}});
  fireEvent.change(await screen.findByRole('spinbutton',{name:'Номер версии'}),{target:{value:'1'}});
  fireEvent.click(screen.getByRole('button',{name:'Открыть версию'}));
  const preview=screen.getByRole('region',{name:'Описание и RACI процесса'});
  expect(within(preview).getByText(/выбранной версии 1/)).toBeTruthy();
  fireEvent.click(within(preview).getByRole('button',{name:'Показать описание версии'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/process-documentation/map/versions/1'));
  expect(request.mock.calls.some(call=>call[0].includes('/process-documentation/map/versions/8'))).toBe(false);
  expect(request.mock.calls.every(call=>typeof call[0]==='string')).toBe(true);
 });
});
