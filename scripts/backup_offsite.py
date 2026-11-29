"""Verified offsite archive publication, then 14 daily / 8 weekly retention."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from .backup_postgres import ROOT, backup
from .stand_refresh import latest_dump, verify_dump

HOST = 'archive-10-10-1-88'
DIRECTORY = '/mnt/archive/ubuntuai/slimteam-pg'
NAME = re.compile(r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\.dump\Z')

# Run on the archive host. Uploads stay private and partial until all checks
# pass; failed verification never removes a previous successful backup.
REMOTE = r'''
import datetime, hashlib, json, os, pathlib, re, shutil, subprocess, sys
root=pathlib.Path('/mnt/archive/ubuntuai/slimteam-pg')
name=sys.argv[1]
if not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\.dump',name): raise SystemExit(2)
partial=root/(name+'.partial')
manifest_path=root/(name+'.json.partial')
manifest=json.loads(manifest_path.read_text())
digest=hashlib.sha256()
with partial.open('rb') as stream:
    for block in iter(lambda:stream.read(1024*1024),b''): digest.update(block)
if partial.stat().st_size != manifest['bytes'] or digest.hexdigest()!=manifest['sha256']: raise SystemExit(3)
# The caller already read this remote .partial back through local PostgreSQL 18
# pg_restore --list. SHA-256 here binds that checked archive to publication.
stamp=datetime.datetime.strptime(name[:16],'%Y%m%dT%H%M%SZ').replace(tzinfo=datetime.timezone.utc)
for folder, slot, keep in [('daily',stamp.strftime('%Y-%m-%d'),14),('weekly',stamp.strftime('%G-W%V'),8)]:
    directory=root/folder
    directory.mkdir(mode=0o700,exist_ok=True)
    destination=directory/(slot+'.dump')
    temporary=directory/(slot+'.dump.partial')
    temporary.unlink(missing_ok=True)
    os.link(partial,temporary)
    os.replace(temporary,destination)
    info=destination.with_suffix('.dump.json')
    info_tmp=info.with_suffix('.json.partial')
    shutil.copyfile(manifest_path,info_tmp); os.chmod(info_tmp,0o600); os.replace(info_tmp,info)
    successful=sorted([p for p in directory.glob('*.dump') if p.with_suffix('.dump.json').is_file()],reverse=True)
    for old in successful[keep:]: old.unlink(); old.with_suffix('.dump.json').unlink()
partial.unlink(); manifest_path.unlink()
print(json.dumps({'verified':True,'backup':name,'bytes':manifest['bytes'],'daily':14,'weekly':8}))
'''


def copy_offsite(dump):
    if not NAME.fullmatch(dump.name):
        raise ValueError('Unexpected dump filename')
    verify_dump(dump)
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=30', '-o', 'ServerAliveCountMax=3', HOST]
    config = Path(os.getenv('SLIMTEAM_SSH_CONFIG', str(Path.home() / '.ssh/config')))
    if config.is_file():
        ssh[1:1] = ['-F', str(config)]
    # flock spans upload, verification and retention, preventing races with a
    # second scheduler run. The local dump remains after any failure.
    import fcntl
    lock_path = ROOT / 'artifacts/backups/offsite.lock'
    lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with lock_path.open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run([*ssh, f'umask 077; mkdir -p {DIRECTORY}'], check=True, timeout=30)
        for path, name in [(dump, dump.name + '.partial'), (dump.with_suffix('.dump.json'), dump.name + '.json.partial')]:
            with path.open('rb') as source:
                subprocess.run([*ssh, f'umask 077; cat > {DIRECTORY}/{name}'], stdin=source, check=True, timeout=1800)
        # Validate the actual copied bytes with the local bundled pg_restore;
        # the archive machine needs only SSH and Python, no PostgreSQL install.
        binary = Path(os.getenv('PG_BIN', str(ROOT / '.tools/postgresql/runtime/usr/lib/postgresql/18/bin')))
        env = dict(os.environ, LD_LIBRARY_PATH=str(ROOT / '.tools/postgresql/runtime/usr/lib/x86_64-linux-gnu'))
        remote = subprocess.Popen([*ssh, f'cat {DIRECTORY}/{dump.name}.partial'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            subprocess.run([str(binary / 'pg_restore'), '--list'], stdin=remote.stdout, env=env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800)
            # --list may stop after the TOC. Drain the rest so SSH can finish
            # successfully rather than receiving SIGPIPE on a valid archive.
            for _ in iter(lambda: remote.stdout.read(1024 * 1024), b''):
                pass
            remote.stdout.close()
            if remote.wait(timeout=30) != 0:
                raise RuntimeError('Cannot read the offsite copy back for verification')
        finally:
            if remote.poll() is None:
                remote.kill()
                remote.wait()
        result = subprocess.run([*ssh, 'python3 - ' + dump.name], input=REMOTE, text=True, check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=300)
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, help='Upload this already completed dump instead of making the daily backup')
    parser.add_argument('--latest', action='store_true', help='Upload newest completed local backup')
    args = parser.parse_args()
    try:
        if args.dump and args.latest:
            raise ValueError('Choose one archive source')
        dump = args.dump or (latest_dump(ROOT / 'artifacts/backups/postgresql') if args.latest else ROOT / backup()['backup'])
        print(json.dumps(copy_offsite(dump.resolve())))
    except Exception as error:
        print(json.dumps({'verified': False, 'error_type': type(error).__name__, 'local_backup_preserved': True}))
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
