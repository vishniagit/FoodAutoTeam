import {useState} from 'react';
import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {api} from '../lib/api';
import {ClaimAttachmentsWorkspace} from '../components/ClaimAttachmentsWorkspace';
import type {User} from '../lib/types';
vi.mock('../lib/api',()=>({api:vi.fn()}));
vi.mock('../components/AttachmentsWorkspace',()=>({AttachmentsWorkspace:({objectId,objectVersion,onChange}:{objectId:string;objectVersion:number;onChange:(version:number)=>Promise<void>})=><div data-testid="evidence">{objectId} v{objectVersion}<button onClick={()=>onChange(objectVersion+1)}>Тест: сохранить вложение</button></div>}));
const user:User={roles:['head'],permissions:['tasks.read','procurement.write'],role_names:{},demo:false};
const path='/tasks-page?source=quality_claim&limit=25';
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
const claim=(id:string,version=1)=>({id,title:'Претензия '+id,source:'quality_claim',version});
const page=(items:ReturnType<typeof claim>[],next_cursor:string|null=null)=>({items,next_cursor,has_more:next_cursor!==null});
beforeEach(()=>vi.mocked(api).mockReset());
describe('claim attachment pagination',()=>{
 it('does not claim an empty list before loading completes and ignores a late old user page',async()=>{
  const old=deferred<ReturnType<typeof page>>();vi.mocked(api).mockReturnValueOnce(old.promise).mockResolvedValueOnce(page([claim('new')]));
  const {rerender}=render(<ClaimAttachmentsWorkspace user={user} revision={0} onChange={async()=>{}}/>);
  expect(screen.getByRole('status',{name:'Загрузка претензий'})).toBeTruthy();expect(screen.queryByText(/доступных претензий нет/)).toBeNull();
  rerender(<ClaimAttachmentsWorkspace user={{...user,roles:['buyer']}} revision={0} onChange={async()=>{}}/>);await screen.findByRole('option',{name:'Претензия new · v1'});
  await act(async()=>old.resolve(page([claim('old')])));expect(screen.queryByRole('option',{name:'Претензия old · v1'})).toBeNull();
 });
 it('loads bounded pages once while pending, encodes cursors and deduplicates changed versions',async()=>{
  const next=deferred<ReturnType<typeof page>>();vi.mocked(api).mockResolvedValueOnce(page([claim('a')],'signed+/=')).mockReturnValueOnce(next.promise);
  render(<ClaimAttachmentsWorkspace user={user} revision={0} onChange={async()=>{}}/>);await screen.findByRole('option',{name:'Претензия a · v1'});
  fireEvent.change(screen.getByRole('combobox'),{target:{value:'a'}});expect(screen.getByTestId('evidence').textContent).toContain('a v1');
  const more=screen.getByRole('button',{name:'Загрузить ещё претензии'});fireEvent.click(more);fireEvent.click(more);
  expect(vi.mocked(api).mock.calls.map(call=>call[0])).toEqual([path,path+'&cursor=signed%2B%2F%3D']);
  await act(async()=>next.resolve(page([claim('a',2),claim('b')])));
  expect(screen.getAllByRole('option')).toHaveLength(3);expect(screen.queryByTestId('evidence')).toBeNull();expect(screen.getByText(/актуальная v2/)).toBeTruthy();
  fireEvent.change(screen.getByRole('combobox'),{target:{value:'a'}});expect(screen.getByTestId('evidence').textContent).toContain('a v2');
 });
 it('ignores late load-more after revision changes and resets the old selection',async()=>{
  const old=deferred<ReturnType<typeof page>>();vi.mocked(api).mockResolvedValueOnce(page([claim('a')],'cursor')).mockReturnValueOnce(old.promise).mockResolvedValueOnce(page([claim('a',3)]));
  const {rerender}=render(<ClaimAttachmentsWorkspace user={user} revision={0} onChange={async()=>{}}/>);await screen.findByRole('option',{name:'Претензия a · v1'});
  fireEvent.change(screen.getByRole('combobox'),{target:{value:'a'}});fireEvent.click(screen.getByRole('button',{name:'Загрузить ещё претензии'}));
  rerender(<ClaimAttachmentsWorkspace user={user} revision={1} onChange={async()=>{}}/>);await screen.findByRole('option',{name:'Претензия a · v3'});
  await act(async()=>old.resolve(page([claim('old')])));expect(screen.queryByRole('option',{name:'Претензия old · v1'})).toBeNull();expect(screen.queryByTestId('evidence')).toBeNull();
 });
 it('requires a new current-version selection after uploaded evidence refreshes root revision',async()=>{
  vi.mocked(api).mockResolvedValueOnce(page([claim('a')])).mockResolvedValueOnce(page([claim('a',2)]));
  function Harness(){const [revision,setRevision]=useState(0);return <ClaimAttachmentsWorkspace user={user} revision={revision} onChange={async()=>{setRevision(value=>value+1);}}/>;}
  render(<Harness/>);await screen.findByRole('option',{name:'Претензия a · v1'});fireEvent.change(screen.getByRole('combobox'),{target:{value:'a'}});
  fireEvent.click(screen.getByRole('button',{name:'Тест: сохранить вложение'}));await screen.findByRole('option',{name:'Претензия a · v2'});expect(screen.queryByTestId('evidence')).toBeNull();
  fireEvent.change(screen.getByRole('combobox'),{target:{value:'a'}});expect(screen.getByTestId('evidence').textContent).toContain('a v2');
 });
 it('keeps an existing page available after a load-more failure so the cursor can be retried',async()=>{
  vi.mocked(api).mockResolvedValueOnce(page([claim('a')],'cursor')).mockRejectedValueOnce(new Error('Временный сбой')).mockResolvedValueOnce(page([claim('b')]));
  render(<ClaimAttachmentsWorkspace user={user} revision={0} onChange={async()=>{}}/>);await screen.findByRole('option',{name:'Претензия a · v1'});fireEvent.click(screen.getByRole('button',{name:'Загрузить ещё претензии'}));
  await screen.findByRole('alert');await waitFor(()=>expect((screen.getByRole('button',{name:'Загрузить ещё претензии'}) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'Загрузить ещё претензии'}));await screen.findByRole('option',{name:'Претензия b · v1'});expect(screen.getByRole('option',{name:'Претензия a · v1'})).toBeTruthy();
 });
});
