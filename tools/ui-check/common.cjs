// Shared login for the UI checks, then the given viewport.
// UI_CHECK_LOGIN and UI_CHECK_PASSWORD select a stand account. COLOR_SCHEME forces the theme.
const {chromium}=require(process.env.PW);
exports.open=async(width,height)=>{
 const login=process.env.UI_CHECK_LOGIN, password=process.env.UI_CHECK_PASSWORD;
 if(!login||!password)throw new Error('Set UI_CHECK_LOGIN and UI_CHECK_PASSWORD for the stand.');
 const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']});
 const page=await browser.newPage({viewport:{width,height},locale:'ru-RU',timezoneId:'Europe/Moscow',colorScheme:process.env.COLOR_SCHEME==='dark'?'dark':'light',hasTouch:process.env.UI_CHECK_TOUCH==='true'});
 const base=process.env.BASE||'http://127.0.0.1:13110';
 const theme=process.env.COLOR_SCHEME==='dark'?'dark':'light';
 await page.route('**/api/v3/me',async route=>{
  const response=await route.fetch();
  if(!response.ok())return route.fulfill({response});
  const me=await response.json();
  if(me.prefs)me.prefs.theme=theme;
  return route.fulfill({response,json:me});
 });
 const authBase=process.env.UI_CHECK_AUTH_BASE||base;
 const headers={origin:authBase};
 const response=await page.request.post(authBase+'/api/auth/local/login',{headers,data:{login,password}});
 if(!response.ok())throw new Error(`Sign-in failed: ${response.status()}`);
 return {browser,page,base,paths:(process.env.PATHS||'/').split(',')};
};
