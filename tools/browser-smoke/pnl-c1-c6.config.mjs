import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../..',import.meta.url)),publicCheck=process.env.PNL_PUBLIC==='1';
const output='../../artifacts/pnl-c1-c6-20261108/'+(publicCheck?'browser-public':'browser');
export default defineConfig({testDir:'./tests',testMatch:publicCheck?'pnl-c1-c6-public.spec.mjs':'pnl-c1-c6.spec.mjs',workers:1,retries:0,timeout:90000,expect:{timeout:15000},
 outputDir:output,reporter:[['list'],['json',{outputFile:output+'/results.json'}]],
 ...(publicCheck?{}:{webServer:{command:'"'+process.execPath+'" scripts/pnl_tasks_preview.mjs',cwd:root,url:'http://127.0.0.1:3121/login',timeout:120000,reuseExistingServer:false,gracefulShutdown:{signal:'SIGTERM',timeout:10000}}}),
 use:{baseURL:publicCheck?'https://slimteam.planner-rm.ru':'http://127.0.0.1:3121',trace:'retain-on-failure',screenshot:'only-on-failure',locale:'ru-RU',timezoneId:'Europe/Moscow',
  launchOptions:{executablePath:path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome'),env:{...process.env,LD_LIBRARY_PATH:[path.join(root,'.tools/browser-libs/root/usr/lib/x86_64-linux-gnu'),path.join(root,'.tools/browser-libs/root/lib/x86_64-linux-gnu'),process.env.LD_LIBRARY_PATH].filter(Boolean).join(':'),FONTCONFIG_FILE:path.join(root,'.tools/browser-libs/fonts.conf')}}},
 projects:[{name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:1000}}},{name:'mobile-390',use:{browserName:'chromium',viewport:{width:390,height:844},isMobile:true,hasTouch:true}}],
});
