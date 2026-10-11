"""Install only this application's cron block, preserving other user jobs."""
import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess

START = '# FOODAUTOTEAM marketplace sync BEGIN'
END = '# FOODAUTOTEAM marketplace sync END'


def cron_block(root, tenant):
    node = root / '.tools/node/bin/node'
    if not node.is_file():
        found = shutil.which('node')
        if not found: raise RuntimeError('Node.js is required')
        node = Path(found)
    flock = shutil.which('flock')
    if not flock: raise RuntimeError('flock is required')
    command = shlex.join([flock, '-n', '-E', '0', str(root/'.tools/marketplace-cron.lock'), str(node),
        str(root/'scripts/marketplace-cron.mjs'), 'tick', '--tenant', tenant])
    command += ' >> '+shlex.quote(str(root/'.tools/marketplace-cron.log'))+' 2>&1'
    return START+'\n* * * * * '+command.replace('%', '\\%')+'\n'+END+'\n'


def replace_block(existing, block):
    lines=existing.splitlines(keepends=True)
    kept=[]; inside=False; found=False
    for line in lines:
        if line.rstrip()==START:
            if inside or found: raise RuntimeError('Duplicate marketplace cron block')
            inside=True;found=True
        elif line.rstrip()==END:
            if not inside: raise RuntimeError('Malformed marketplace cron block')
            inside=False
        elif not inside: kept.append(line)
    if inside: raise RuntimeError('Unclosed marketplace cron block')
    previous=''.join(kept)
    return previous+('' if not previous or previous.endswith('\n') else '\n')+block


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--install', action='store_true')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    (root/'.tools').mkdir(exist_ok=True)
    block=cron_block(root,args.tenant)
    if not args.install:
        print(block,end='');return
    current=subprocess.run(['crontab','-l'],capture_output=True,text=True)
    if current.returncode and 'no crontab' not in current.stderr.lower():
        raise RuntimeError('Could not read current user crontab')
    existing=current.stdout if not current.returncode else ''
    desired=replace_block(existing,block)
    backup=root/'.tools/marketplace-crontab.before'
    if not backup.exists():
        with os.fdopen(os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as output: output.write(existing)
    if desired!=existing:
        subprocess.run(['crontab','-'],input=desired,text=True,check=True)
    verified=subprocess.run(['crontab','-l'],capture_output=True,text=True,check=True).stdout
    if verified!=desired: raise RuntimeError('Installed crontab differs from expected content')
    print('Foodautoteam marketplace cron installed: every minute; other entries preserved.')


if __name__=='__main__':main()
