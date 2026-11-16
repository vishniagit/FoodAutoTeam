// Original detectors and route enumeration; six viewports share one Chromium.
const fs=require('fs'),path=require('path'),{spawnSync}=require('child_process');
const root=process.cwd(),original=path.join(root,'tools/ui-check/sweep.cjs');
let source=fs.readFileSync(original,'utf8');
const start=source.indexOf('async function sweepRole(role) {'),end=source.indexOf('\nasync function sweepCombo',start);
if(start<0||end<0)throw Error('Sweep driver changed');
source=source.slice(0,start)+`async function sweepRole(role) {
  if (!browser || !browser.isConnected()) browser = await launch();
  const auth=await browser.newContext();
  const response=await auth.request.post(BASE+'/api/auth/local/login',{headers:{origin:process.env.AUTH_ORIGIN||BASE},data:{login:process.env[role.toUpperCase()+'_LOGIN'],password:process.env[role.toUpperCase()+'_PASSWORD']}});
  if(!response.ok())throw Error('Stand login status '+response.status());
  sessions.set(role,await auth.cookies());await auth.close();
  const work=THEMES.flatMap(theme=>WIDTHS.map(width=>({theme,width})));let next=0;
  await Promise.all(Array.from({length:6},async()=>{
    while(next<work.length){const {theme,width}=work[next++];
      for(let attempt=1;attempt<=3;attempt++){
        try{await sweepCombo(role,theme,width);break;}
        catch(error){process.stdout.write('! '+role+' '+theme+' '+width+' attempt '+attempt+': '+String(error.message).split('\\n')[0]+'\\n');
          if(attempt===3)defects.push({type:'sweep-error',text:String(error.message).slice(0,200),role,theme,width,route:'',tab:''});
        }
      }writeResults();
    }
  }));
}
`+source.slice(end);
source=source.replace("require('./interactions.cjs')",`require(${JSON.stringify(path.join(root,'tools/ui-check/interactions.cjs'))})`);
source=source.replace("path.join(__dirname, '../../apps/platform/src/experience/section-routing.ts')",JSON.stringify(path.join(root,'apps/platform/src/experience/section-routing.ts')));
const temporary=path.join(process.env.TMPDIR,'sweep-parallel-generated.cjs');fs.writeFileSync(temporary,source);
if (!process.env.GENERATE_ONLY) { const result=spawnSync(process.execPath,[temporary],{stdio:'inherit',env:process.env});process.exitCode=result.status??1; }
