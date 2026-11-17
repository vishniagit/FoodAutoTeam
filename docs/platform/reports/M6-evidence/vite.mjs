import {createServer} from '/home/vishnia/Foodautoteam-wt/M6/apps/platform/node_modules/vite/dist/node/index.js';
const server=await createServer({root:process.env.M6_ROOT || '/home/vishnia/Foodautoteam-wt/M6/apps/platform',cacheDir:'/tmp/codex-M6-work/vite-cache',server:{host:'127.0.0.1',port:13172,strictPort:true,hmr:false}});
await server.listen();

import {existsSync} from 'node:fs';
const timer=setInterval(async()=>{if(existsSync('/tmp/codex-M6-work/stop-vite')){clearInterval(timer);await server.close();process.exit(0);}},200);
