import type { Metadata, Viewport } from 'next';
import {connection} from 'next/server';
import './globals.css';
import './features.css';
import './operations.css';
import './samples.css';
import './workload.css';
import './planning.css';
import './radar.css';
import './task-types.css';
import './contracts.css';
import './quarantine.css';
import './notification-settings.css';
export const metadata: Metadata = { title: 'FoodAutoTeam — рабочее пространство', description: 'Единая платформа для продуктовой команды', manifest: '/manifest.webmanifest', appleWebApp:{ capable:true, title:'Slim Team', statusBarStyle:'default' }, icons:{apple:'/icon-192.png'} };
export const viewport: Viewport = { themeColor: '#25644b', width: 'device-width', initialScale: 1, viewportFit: 'cover' };
import {Polyfills} from './Polyfills';
export default async function Layout({children}:{children:React.ReactNode}) { await connection(); return <html lang="ru"><body><Polyfills/>{children}</body></html>; }

import './disposal.css';
import './calendar.css';
import './food-specs.css';

import './approvals-v11.css';

import './analytics.css';

import './modern-workspace.css';

import './workbench.css';

import './material-workspace.css';

import './adaptive-workspace.css';

import "../ui/tokens.css";
