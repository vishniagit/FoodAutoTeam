import base from './yandex.config.mjs';
export default {...base,testMatch:'module-visibility.spec.mjs',outputDir:'../../artifacts/module-visibility-browser',
 use:{...base.use,baseURL:process.env.MODULE_VISIBILITY_BASE_URL||'http://127.0.0.1:3112'}};
