import original from './yandex.config.mjs';
export default {...original,testMatch:'marketplace-analytics.spec.mjs',outputDir:'../../artifacts/marketplace-analytics-browser',
 use:{...original.use,baseURL:process.env.YANDEX_BASE_URL||'http://127.0.0.1:3107'},
 projects:[{name:'desktop',use:{viewport:{width:1280,height:900}}},{name:'tablet',use:{viewport:{width:768,height:1024}}},{name:'mobile',use:{viewport:{width:390,height:844},isMobile:true,hasTouch:true}}]};
