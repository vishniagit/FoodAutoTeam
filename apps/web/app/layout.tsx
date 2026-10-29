import type { Metadata, Viewport } from 'next';
import localFont from 'next/font/local';
import {connection} from 'next/server';
import {headers} from 'next/headers';
import {themeScript} from '../lib/theme';
import './globals.css';
import './legacy-modules.css';
import './workspace-theme.css';
import '../ui/workspace.css';
import '../ui/foundation.css';
import '../ui/density.css';
import '../ui/modern.css';
// 107 KB web cut of the PDF font (app/fonts/README.md); still not preloaded, see 4ece2ab.
const workspaceFont=localFont({src:'./fonts/NotoSans-Web.woff2',variable:'--font-workspace',weight:'300 800',display:'swap',preload:false});
export const metadata: Metadata = { title: 'FoodAutoTeam — рабочее пространство', description: 'Единая платформа для продуктовой команды', manifest: '/manifest.webmanifest', appleWebApp:{ capable:true, title:'FoodAutoTeam', statusBarStyle:'default' }, icons:{apple:'/icon-192.png'} };
export const viewport: Viewport = { themeColor: [{media:'(prefers-color-scheme: light)',color:'#5b4bd9'},{media:'(prefers-color-scheme: dark)',color:'#14182a'}], width: 'device-width', initialScale: 1, viewportFit: 'cover' };
import {Polyfills} from './Polyfills';
export default async function Layout({children}:{children:React.ReactNode}) { await connection(); const nonce=(await headers()).get('x-nonce')??undefined; return <html lang="ru" className={workspaceFont.variable} suppressHydrationWarning><head><script nonce={nonce} dangerouslySetInnerHTML={{__html:themeScript}}/></head><body><Polyfills/>{children}</body></html>; }
