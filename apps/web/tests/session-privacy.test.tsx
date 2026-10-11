import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,describe,expect,it,vi} from 'vitest';
import {SessionWorkspace} from '../components/SessionWorkspace';
import {api} from '../lib/api';
import type {User} from '../lib/types';

vi.mock('../lib/api',()=>({api:vi.fn()}));
const mockedApi=vi.mocked(api);
const head=():User=>({roles:['head'],permissions:['team.write'],role_names:{head:'Руководитель'},demo:false});
const member:User={roles:['buyer'],permissions:['tasks.read'],role_names:{buyer:'Закупщик'},demo:false};
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
function state(scope:'own'|'tenant',subject:string){return {scope,can_manage_tenant:true,sessions:[{id:subject,kind:'oidc',subject,roles:['buyer'],expires_at:'2026-12-01T00:00:00Z',is_current:false}]};}
beforeEach(()=>mockedApi.mockReset());

describe('Приватность сессий при смене пользователя и области',()=>{
 it('игнорирует поздний ответ команды после перехода к своим сессиям',async()=>{
  const pending=deferred<unknown>();
  mockedApi.mockResolvedValueOnce(state('own','own-first')).mockReturnValueOnce(pending.promise).mockResolvedValueOnce(state('own','own-final'));
  render(<SessionWorkspace user={head()}/>);
  await screen.findByText('own-first');
  fireEvent.change(screen.getByLabelText('Область'),{target:{value:'tenant'}});
  fireEvent.change(screen.getByLabelText('Область'),{target:{value:'own'}});
  await screen.findByText('own-final');
  await act(async()=>pending.resolve(state('tenant','private-team')));
  expect(screen.queryByText('private-team')).toBeNull();
  expect(screen.getByText('own-final')).toBeTruthy();
 });

 it('сбрасывает командную область при потере прав и отбрасывает прежний ответ',async()=>{
  const pending=deferred<unknown>();
  mockedApi.mockResolvedValueOnce(state('own','manager')).mockReturnValueOnce(pending.promise).mockResolvedValueOnce(state('own','member'));
  const view=render(<SessionWorkspace user={head()}/>);
  await screen.findByText('manager');
  fireEvent.change(screen.getByLabelText('Область'),{target:{value:'tenant'}});
  view.rerender(<SessionWorkspace user={member}/>);
  await screen.findByText('member');
  await act(async()=>pending.resolve(state('tenant','private-previous-team')));
  expect(screen.queryByLabelText('Область')).toBeNull();
  expect(screen.queryByText('private-previous-team')).toBeNull();
  expect(mockedApi).toHaveBeenLastCalledWith('/sessions?scope=own');
 });

 it('разделяет одинаковые права разных входов и немедленно очищает данные',async()=>{
  const pending=deferred<unknown>();
  mockedApi.mockResolvedValueOnce(state('own','previous-identity')).mockReturnValueOnce(pending.promise);
  const view=render(<SessionWorkspace user={head()}/>);
  await screen.findByText('previous-identity');
  view.rerender(<SessionWorkspace user={head()}/>);
  expect(screen.queryByText('previous-identity')).toBeNull();
  await act(async()=>pending.resolve(state('own','new-identity')));
  expect(screen.getByText('new-identity')).toBeTruthy();
 });

 it('позднее завершение старого входа не завершает новый вход',async()=>{
  const pending=deferred<unknown>(),signedOut=vi.fn(),notify=vi.fn();
  mockedApi.mockResolvedValueOnce(state('own','previous')).mockReturnValueOnce(pending.promise).mockResolvedValueOnce(state('own','current'));
  const view=render(<SessionWorkspace user={head()} onSignedOut={signedOut} notify={notify}/>);
  await screen.findByText('previous');
  fireEvent.click(screen.getByRole('button',{name:'Завершить все мои сессии и выйти'}));
  await waitFor(()=>expect(mockedApi).toHaveBeenCalledWith('/sessions/revoke-own','POST',{include_current:true}));
  view.rerender(<SessionWorkspace user={head()} onSignedOut={signedOut} notify={notify}/>);
  await screen.findByText('current');
  await act(async()=>pending.resolve({current_revoked:true}));
  expect(signedOut).not.toHaveBeenCalled();
  expect(notify).not.toHaveBeenCalled();
  expect(screen.getByText('current')).toBeTruthy();
 });

 it('отбрасывает обновление после отзыва, когда область уже изменена',async()=>{
  const pending=deferred<unknown>(),notify=vi.fn();
  mockedApi.mockResolvedValueOnce(state('own','own')).mockResolvedValueOnce(state('tenant','team')).mockResolvedValueOnce({current_revoked:false}).mockReturnValueOnce(pending.promise).mockResolvedValueOnce(state('own','own-final'));
  render(<SessionWorkspace user={head()} notify={notify}/>);
  await screen.findByText('own');
  fireEvent.change(screen.getByLabelText('Область'),{target:{value:'tenant'}});
  await screen.findByText('team');
  fireEvent.click(screen.getByRole('button',{name:'Завершить другие мои сессии'}));
  await waitFor(()=>expect(mockedApi).toHaveBeenCalledTimes(4));
  fireEvent.change(screen.getByLabelText('Область'),{target:{value:'own'}});
  await screen.findByText('own-final');
  await act(async()=>pending.resolve(state('tenant','private-stale-refresh')));
  expect(screen.queryByText('private-stale-refresh')).toBeNull();
  expect(notify).not.toHaveBeenCalled();
 });

 it('не отображает ответ другой области и не даёт командную область без права',async()=>{
  mockedApi.mockResolvedValue(state('tenant','unexpected-private'));
  render(<SessionWorkspace user={{...head(),permissions:['tasks.read']}}/>);
  expect(await screen.findByRole('alert')).toHaveProperty('textContent','Область ответа изменилась. Обновите сессии.');
  expect(screen.queryByText('unexpected-private')).toBeNull();
  expect(screen.queryByLabelText('Область')).toBeNull();
  expect(mockedApi).toHaveBeenCalledWith('/sessions?scope=own');
 });
});
