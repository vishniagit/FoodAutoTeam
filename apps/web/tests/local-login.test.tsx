import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import {LocalLogin} from '../features/auth/LocalLogin';
import {api} from '../lib/api';
import {localNext} from '../lib/localNext';
const nav=vi.hoisted(()=>({replace:vi.fn(),next:'/'}));
vi.mock('next/navigation',()=>({useRouter:()=>({replace:nav.replace}),useSearchParams:()=>new URLSearchParams({next:nav.next})}));
vi.mock('../lib/api',()=>({api:vi.fn(async()=>({ok:true}))}));
beforeEach(()=>{window.history.replaceState(null,'','/login');nav.replace.mockReset();nav.next='/';vi.mocked(api).mockClear()});
it('rejects external return paths and normalization tricks',()=>{
 for(const path of ['//untrusted.test','/\n/untrusted.test','/path/..//untrusted.test','/\\untrusted.test','javascript:alert(1)'])expect(localNext(path,'https://workspace.example.test')).toBe('/');
 expect(localNext('/finance/expenses?quick=1','https://workspace.example.test')).toBe('/finance/expenses?quick=1');
});
it('posts private credentials in the request body and follows only local next URLs',async()=>{
 nav.next='//untrusted.test';render(<LocalLogin/>);
 fireEvent.change(screen.getByLabelText('Логин'),{target:{value:'administrator'}});
 fireEvent.change(screen.getByLabelText('Пароль'),{target:{value:'synthetic-password'}});
 fireEvent.submit(screen.getByRole('button',{name:'Войти'}).closest('form')!);
 await waitFor(()=>expect(nav.replace).toHaveBeenCalledWith('/'));
 expect(api).toHaveBeenCalledWith('/auth/local/login','POST',{login:'administrator',password:'synthetic-password'});
});
it('takes the one-use token from the fragment, removes it and requires matching passwords',async()=>{
 window.history.replaceState(null,'','/login#setup=synthetic-setup-token');render(<LocalLogin/>);
 await screen.findByLabelText('Новый пароль');
 expect(window.location.hash).toBe('');
 expect(vi.mocked(api)).not.toHaveBeenCalled();
 fireEvent.change(screen.getByLabelText('Новый пароль'),{target:{value:'synthetic-password'}});
 fireEvent.change(screen.getByLabelText('Повторите пароль'),{target:{value:'different-password'}});
 fireEvent.submit(screen.getByRole('button',{name:'Сохранить пароль и войти'}).closest('form')!);
 expect(await screen.findByText('Пароли не совпадают')).toBeTruthy();expect(api).not.toHaveBeenCalled();
 fireEvent.change(screen.getByLabelText('Повторите пароль'),{target:{value:'synthetic-password'}});
 fireEvent.submit(screen.getByRole('button',{name:'Сохранить пароль и войти'}).closest('form')!);
 await waitFor(()=>expect(api).toHaveBeenCalledWith('/auth/local/setup','POST',{token:'synthetic-setup-token',password:'synthetic-password'}));
});
