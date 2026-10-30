'use client';
import {useSyncExternalStore} from 'react';
import {Check,Monitor,Moon,Sun,type LucideIcon} from 'lucide-react';
import {applyTheme,readTheme,subscribeTheme,type Theme} from '../../lib/theme';

const OPTIONS:[Theme,string,LucideIcon][]=[['system','Как в системе',Monitor],['light','Светлая',Sun],['dark','Тёмная',Moon]];

/** Three named choices for the page menu; the current one is pressed. */
export function ThemeToggle(){
 const theme=useSyncExternalStore(subscribeTheme,readTheme,()=>'system' as Theme);
 return <>{OPTIONS.map(([value,label,Icon])=><button type="button" className="fat-control" key={value} aria-pressed={theme===value} onClick={()=>applyTheme(value)}><span><Icon size={16} aria-hidden="true"/>{label}</span>{theme===value&&<Check size={16} aria-hidden="true"/>}</button>)}</>;
}
