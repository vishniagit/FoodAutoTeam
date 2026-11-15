"""P16 local acceptance, one API and one Vite on assigned ports; always cleaned."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from tests.platform_autopilot_browser_fixture import stand_environment


def main():
    config=stand_environment()
    from sqlalchemy.engine import make_url
    assert make_url(config['DATABASE_URL']).database=='slimteam_stand'
    for port in (13116,13117):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            probe.bind(('127.0.0.1',port))
    temporary=Path(tempfile.mkdtemp(prefix='codex-P16-browser-'))
    node=str(ROOT/'.tools/node/bin/node')
    env={**os.environ,**config,'PATH':str(ROOT/'.tools/node/bin')+':'+os.environ['PATH'],
        'TMPDIR':str(temporary),'P16_BROWSER_DATABASE':str(temporary/'browser.db'),'P16_OUTPUT_DIR':str(temporary/'results'),
        'PYTHONDONTWRITEBYTECODE':'1','WEB_ORIGIN':'http://127.0.0.1:13116','P4_API_ORIGIN':'http://127.0.0.1:13117',
        'P4_CACHE_DIR':str(temporary/'vite'),'P2_DIST_DIR':str(temporary/'dist'),
        'FONTCONFIG_FILE':str(ROOT/'.tools/browser-libs/fonts.conf'),
        'LD_LIBRARY_PATH':':'.join(str(ROOT/p) for p in ('.tools/browser-libs/root/usr/lib/x86_64-linux-gnu','.tools/browser-libs/root/lib/x86_64-linux-gnu','.tools/browser-extra-libs/root/usr/lib/x86_64-linux-gnu'))}
    processes=[];handles=[]
    try:
        def launch(args,cwd,name):
            handle=(temporary/(name+'.log')).open('w');handles.append(handle)
            process=subprocess.Popen(args,cwd=cwd,env=env,stdout=handle,stderr=handle);processes.append(process);return process
        built=launch([node,'node_modules/vite/bin/vite.js','build'],ROOT/'apps/platform','build')
        if built.wait()!=0:raise RuntimeError('P16 build failed')
        launch([sys.executable,'-m','uvicorn','tests.platform_task_tools_browser:create_app','--factory','--host','127.0.0.1','--port','13117','--no-access-log','--log-level','warning'],ROOT,'api')
        launch([node,'node_modules/vite/bin/vite.js','preview','--host','127.0.0.1','--port','13116','--strictPort'],ROOT/'apps/platform','vite')
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for url in ('http://127.0.0.1:13117/openapi.json','http://127.0.0.1:13116/'):
            for _ in range(200):
                try:
                    with opener.open(url,timeout=1) as response:
                        if response.status==200:break
                except Exception:time.sleep(.1)
            else:
                # Logs contain no request bodies, credentials or environment.
                print((temporary/'api.log').read_text()[-5000:]);raise RuntimeError('P16 server did not start')
        return subprocess.run([node,'node_modules/@playwright/test/cli.js','test','--config','playwright.p16.config.ts',*sys.argv[1:]],cwd=ROOT/'apps/platform',env=env).returncode
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:process.wait(timeout=8)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=3)
        for handle in handles:handle.close()
        shutil.rmtree(temporary)


if __name__=='__main__':raise SystemExit(main())
