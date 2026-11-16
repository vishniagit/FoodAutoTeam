import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const root=fileURLToPath(new URL('../..',import.meta.url));
const libraries=path.join(root,'.tools/browser-libs/root/usr/lib/x86_64-linux-gnu');
const systemLibraries=path.join(root,'.tools/browser-libs/root/lib/x86_64-linux-gnu');
const browser=path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome');
const launchOptions=existsSync(libraries)?{...(existsSync(browser)?{executablePath:browser}:{}),env:{...process.env,LD_LIBRARY_PATH:[libraries,systemLibraries,process.env.LD_LIBRARY_PATH].filter(Boolean).join(path.delimiter),FONTCONFIG_FILE:path.join(root,'.tools/browser-libs/fonts.conf')}}:undefined;

export default defineConfig({
 testDir:'./tests',testMatch:'p31b-old-web-no-deadline.spec.mjs',workers:1,fullyParallel:false,retries:0,timeout:45000,
 outputDir:process.env.P31B_EVIDENCE_DIR??'/tmp/codex-P31b-browser',reporter:[['list']],
 use:{launchOptions,baseURL:'http://127.0.0.1:13184',locale:'ru-RU',serviceWorkers:'block',trace:'off',screenshot:'only-on-failure'},
 projects:[
  {name:'1440-light',use:{browserName:'chromium',viewport:{width:1440,height:1000},colorScheme:'light'}},
  {name:'1920-dark',use:{browserName:'chromium',viewport:{width:1920,height:1080},colorScheme:'dark'}},
  {name:'390-light',use:{browserName:'chromium',viewport:{width:390,height:844},isMobile:true,hasTouch:true,colorScheme:'light'}},
 ],
 webServer:{command:'node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 13184',cwd:path.join(root,'apps/web'),url:'http://127.0.0.1:13184',reuseExistingServer:false,timeout:60000,gracefulShutdown:{signal:'SIGTERM',timeout:5000}},
});
