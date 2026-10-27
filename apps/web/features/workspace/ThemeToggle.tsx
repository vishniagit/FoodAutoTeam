'use client';
import {useEffect,useState} from 'react';
import {Monitor,Moon,Sun} from 'lucide-react';
import {applyTheme,readTheme,type Theme} from '../../lib/theme';
import {Button} from '../../ui';

const NEXT:Record<Theme,Theme>={system:'light',light:'dark',dark:'system'};
const LABEL:Record<Theme,string>={system:'Тема: как в системе',light:'Тема: светлая',dark:'Тема: тёмная'};
const ICON={system:Monitor,light:Sun,dark:Moon};

/** One button cycling system → light → dark; the label names the current theme. */
export function ThemeToggle(){
 const [theme,setTheme]=useState<Theme>('system');
 useEffect(()=>setTheme(readTheme()),[]);
 const Icon=ICON[theme];
 return <Button variant="secondary" aria-label={LABEL[theme]} title={LABEL[theme]+'. Нажмите, чтобы сменить'} onClick={()=>{const next=NEXT[theme];applyTheme(next);setTheme(next);}}><Icon size={17} aria-hidden="true"/></Button>;
}
