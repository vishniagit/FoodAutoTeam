"""Read verification receipts from the local user journal without exposing log messages."""
import json
import subprocess
from datetime import datetime, timezone

LOCAL_BACKUP = 'slimteam-postgres-backup.service'
OFFSITE_BACKUP = 'slimteam-offsite-backup.service'


def receipts(unit, key, since):
    result = subprocess.run(
        ['journalctl', '--user', '--unit', unit, '--since', '@' + str(int(since.timestamp())),
         '--output=json', '--no-pager'],
        check=True, capture_output=True, encoding='utf-8', timeout=15,
    )
    for line in result.stdout.splitlines():
        try:
            entry = json.loads(line)
            at = datetime.fromtimestamp(int(entry['__REALTIME_TIMESTAMP']) / 1_000_000, timezone.utc)
            body = json.loads(entry['MESSAGE'])
            if at >= since and isinstance(body, dict) and body.get(key) is True:
                yield at, body
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
