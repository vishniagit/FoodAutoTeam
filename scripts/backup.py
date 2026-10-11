"""Create and verify a local SQLite backup without resetting the live database."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
from datetime import datetime, timezone


def backup(source: Path, destination: Path):
    if not source.is_file(): raise ValueError('Source database does not exist')
    if destination.exists() or destination.resolve() == source.resolve(): raise ValueError('Destination must be a new file')
    destination.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f'file:{source.resolve().as_posix()}?mode=ro', uri=True)
    try:
        dst = sqlite3.connect(destination)
        try: src.backup(dst)
        finally: dst.close()
    finally: src.close()
    restored = sqlite3.connect(':memory:')
    dst = sqlite3.connect(f'file:{destination.resolve().as_posix()}?mode=ro', uri=True)
    try:
        dst.backup(restored)
        integrity = restored.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok': raise RuntimeError('Backup failed integrity check')
        tables = [r[0] for r in restored.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        counts = {name: restored.execute('SELECT COUNT(*) FROM "'+name.replace('"','""')+'"').fetchone()[0] for name in tables}
        report = {'source': str(source.resolve()), 'backup': str(destination.resolve()), 'verified_at': datetime.now(timezone.utc).isoformat(), 'integrity': integrity, 'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(), 'restored_row_counts': counts}
    finally:
        restored.close()
        dst.close()
    destination.with_suffix(destination.suffix+'.report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, default=Path('slimteam.db'))
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(backup(args.source, args.destination), ensure_ascii=False))
