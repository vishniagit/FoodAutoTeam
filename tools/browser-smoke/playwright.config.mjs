import {defineConfig} from '@playwright/test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
export default defineConfig({
  testDir:'./tests',
  fullyParallel:false,
  workers:1,
  forbidOnly:Boolean(process.env.CI),
  retries:0,
  timeout:30000,
  outputDir:path.join(root,'artifacts/browser-smoke'),
  reporter:[['list']],
  use:{baseURL:'http://127.0.0.1:3001',trace:'retain-on-failure',screenshot:'only-on-failure'},
  projects:[
    {name:'desktop',use:{browserName:'chromium',viewport:{width:1280,height:900}}},
    {name:'mobile',use:{browserName:'chromium',viewport:{width:390,height:844},isMobile:true,hasTouch:true}},
  ],
  webServer:{
    command:'node scripts/ci-browser-smoke.mjs',
    cwd:root,
    url:'http://127.0.0.1:3001',
    reuseExistingServer:false,
    timeout:60000,
    gracefulShutdown:{signal:'SIGTERM',timeout:5000},
  },
});
