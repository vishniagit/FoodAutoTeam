import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const libraries=path.join(root,'.tools/browser-libs/root');
const launchOptions={executablePath:path.join(root,'.tools/browsers/chromium-1243/chrome-linux64/chrome'),env:{...process.env,LD_LIBRARY_PATH:libraries+'/usr/lib/x86_64-linux-gnu:'+libraries+'/lib/x86_64-linux-gnu',FONTCONFIG_FILE:path.join(root,'.tools/browser-libs/fonts.conf')}};
export default defineConfig({testDir:'./tests',testMatch:['discovery-selection.spec.mjs','discovery.spec.mjs'],workers:1,timeout:180000,retries:0,
 outputDir:'../../artifacts/discovery-selection/browser',reporter:[['list']],
 use:{baseURL:'http://127.0.0.1:3113',actionTimeout:20000,navigationTimeout:60000,trace:'retain-on-failure',screenshot:'only-on-failure',launchOptions},
 projects:[{name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:1000}}},{name:'mobile',use:{browserName:'chromium',viewport:{width:390,height:844},isMobile:true,hasTouch:true,locale:'ru-RU'}}],
 webServer:{command:path.join(root,'.tools/node/bin/node')+' scripts/discovery-selection-preview.mjs',cwd:root,url:'http://127.0.0.1:3113/login',reuseExistingServer:false,timeout:180000,gracefulShutdown:{signal:'SIGTERM',timeout:10000}},
});
