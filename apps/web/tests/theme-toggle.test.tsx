import {fireEvent,render,screen} from '@testing-library/react';
import {beforeEach,expect,it} from 'vitest';
import {ThemeToggle} from '../features/workspace/ThemeToggle';
import {themeScript,THEME_KEY} from '../lib/theme';

beforeEach(()=>{localStorage.clear();document.documentElement.removeAttribute('data-theme');});

it('cycles system, light and dark and remembers the choice',()=>{
 render(<ThemeToggle/>);
 fireEvent.click(screen.getByRole('button',{name:'Тема: как в системе'}));
 expect(document.documentElement.dataset.theme).toBe('light');
 fireEvent.click(screen.getByRole('button',{name:'Тема: светлая'}));
 expect(document.documentElement.dataset.theme).toBe('dark');
 expect(localStorage.getItem(THEME_KEY)).toBe('dark');
 fireEvent.click(screen.getByRole('button',{name:'Тема: тёмная'}));
 expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
 expect(localStorage.getItem(THEME_KEY)).toBeNull();
});

it('the head script applies only a known saved theme',()=>{
 localStorage.setItem(THEME_KEY,'dark');new Function(themeScript)();
 expect(document.documentElement.dataset.theme).toBe('dark');
 document.documentElement.removeAttribute('data-theme');localStorage.setItem(THEME_KEY,'"><img>');new Function(themeScript)();
 expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
});
