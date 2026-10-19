import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
export default defineConfig({
 testDir:'./tests',testMatch:'dense-workspace.spec.mjs',workers:1,retries:0,timeout:90000,
 outputDir:path.join(root,'artifacts/browser-smoke/dense'),reporter:[['list']],
 use:{baseURL:'http://127.0.0.1:18080',trace:'retain-on-failure',screenshot:'only-on-failure'},
 projects:[
  {name:'laptop',use:{browserName:'chromium',viewport:{width:1280,height:720}}},
  {name:'desktop',use:{browserName:'chromium',viewport:{width:1440,height:900}}},
  {name:'tablet',use:{browserName:'chromium',viewport:{width:820,height:1180}}},
  {name:'mobile',use:{browserName:'chromium',viewport:{width:390,height:844},isMobile:true,hasTouch:true}},
 ],
 webServer:{command:'node scripts/autopilot-browser-smoke.mjs',cwd:root,url:'http://127.0.0.1:18080/login',
  reuseExistingServer:false,timeout:60000,gracefulShutdown:{signal:'SIGTERM',timeout:5000}},
});
