import type { Metadata, Viewport } from 'next';
import localFont from 'next/font/local';
import {connection} from 'next/server';
import './globals.css';
import './features.css';
import './operations.css';
import './task-types.css';
import './notification-settings.css';
const workspaceFont=localFont({src:'../../../assets/fonts/NotoSans-Regular.ttf',variable:'--font-workspace',weight:'100 900',display:'swap'});
export const metadata: Metadata = { title: 'FoodAutoTeam — рабочее пространство', description: 'Единая платформа для продуктовой команды', manifest: '/manifest.webmanifest', appleWebApp:{ capable:true, title:'FoodAutoTeam', statusBarStyle:'default' }, icons:{apple:'/icon-192.png'} };
export const viewport: Viewport = { themeColor: '#6255d9', width: 'device-width', initialScale: 1, viewportFit: 'cover' };
import {Polyfills} from './Polyfills';
export default async function Layout({children}:{children:React.ReactNode}) { await connection(); return <html lang="ru" className={workspaceFont.variable}><body><Polyfills/>{children}</body></html>; }

import './calendar.css';


import './analytics.css';

import './modern-workspace.css';

import './workbench.css';

import './material-workspace.css';

import './adaptive-workspace.css';

import "../ui/tokens.css";
import "../ui/actions.css";
import "../ui/workspace.css";

import "../ui/design-system.css";

import "../ui/foundation.css";
import "../ui/density.css";
