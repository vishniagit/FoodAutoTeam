import {fireEvent,render,screen} from '@testing-library/react';
import {beforeEach,expect,it} from 'vitest';
import {ThemeToggle} from '../features/workspace/ThemeToggle';
import {themeScript,THEME_KEY} from '../lib/theme';

beforeEach(()=>{localStorage.clear();document.documentElement.removeAttribute('data-theme');});

it('offers system, light and dark by name and remembers the choice',()=>{
 render(<ThemeToggle/>);
 expect(screen.getByRole('button',{name:'Как в системе'}).getAttribute('aria-pressed')).toBe('true');
 fireEvent.click(screen.getByRole('button',{name:'Светлая'}));
 expect(document.documentElement.dataset.theme).toBe('light');
 fireEvent.click(screen.getByRole('button',{name:'Тёмная'}));
 expect(document.documentElement.dataset.theme).toBe('dark');
 expect(localStorage.getItem(THEME_KEY)).toBe('dark');
 expect(screen.getByRole('button',{name:'Тёмная'}).getAttribute('aria-pressed')).toBe('true');
 fireEvent.click(screen.getByRole('button',{name:'Как в системе'}));
 expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
 expect(localStorage.getItem(THEME_KEY)).toBeNull();
});

it('the head script applies only a known saved theme',()=>{
 localStorage.setItem(THEME_KEY,'dark');new Function(themeScript)();
 expect(document.documentElement.dataset.theme).toBe('dark');
 document.documentElement.removeAttribute('data-theme');localStorage.setItem(THEME_KEY,'"><img>');new Function(themeScript)();
 expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
});
