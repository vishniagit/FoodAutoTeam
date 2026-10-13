// Shared login for the UI checks: demo sign-in, then the given viewport.
const {chromium}=require(process.env.PW);
exports.open=async(width,height)=>{
 const browser=await chromium.launch({executablePath:process.env.CH,args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']});
 const page=await browser.newPage({viewport:{width,height}});
 const base=process.env.BASE||'http://127.0.0.1:3000';
 await page.goto(base+'/login');await page.waitForTimeout(1500);
 await page.getByRole('button',{name:'Открыть демо',exact:true}).click();await page.waitForTimeout(3000);
 return {browser,page,base,paths:(process.env.PATHS||'/').split(',')};
};
