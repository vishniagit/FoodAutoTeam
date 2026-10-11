import {spawnSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import path from 'node:path';

export function pythonRuntime(root=process.cwd()) {
  const windows=process.platform==='win32';
  const venv=path.resolve(root,windows?'.venv/Scripts/python.exe':'.venv/bin/python');
  if(!existsSync(venv))throw new Error('Сначала создайте .venv и установите зависимости API.');
  if(!windows)return {python:venv,pythonPath:path.resolve(root)};
  const result=spawnSync(venv,['-c','import json,sys,sysconfig; print(json.dumps({"python":sys._base_executable,"libraries":sysconfig.get_path("purelib")}))'],{encoding:'utf8',windowsHide:true,timeout:10000});
  if(result.status!==0)throw new Error('Не удалось определить Python рабочего окружения.');
  const runtime=JSON.parse(result.stdout);
  if(typeof runtime.python!=='string'||typeof runtime.libraries!=='string'||!existsSync(runtime.python)||!existsSync(runtime.libraries))throw new Error('Python рабочего окружения отсутствует.');
  // A Windows venv launcher has a separate child PID. Run the interpreter
  // directly so stopping our child handle also stops the actual API/worker.
  return {python:runtime.python,pythonPath:[path.resolve(root),runtime.libraries].join(path.delimiter)};
}
