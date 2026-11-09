"""Load the block instructions (docs/knowledge/blocks/*.md) into one organization's knowledge base.

Each file becomes a document: front matter gives code, title, owner, review date and
roles; every `## Title {#key}` heading starts a section. Markdown is turned into the
plain text the knowledge screen shows. A new document is created through the same
code as POST /knowledge, a changed one gets a new version through the versions
endpoint (CAS and audit included); an unchanged file writes nothing.

    DATABASE_URL=... python scripts/knowledge_blocks.py --tenant demo [--dry-run]
"""
import argparse
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
BLOCKS = ROOT/'docs'/'knowledge'/'blocks'
ACTOR = 'system:knowledge-blocks'


def plain(markdown):
    """Tables become «column: value» lines; emphasis and code marks are dropped."""
    lines, header = [], None
    for line in markdown.strip().splitlines():
        if line.startswith('|'):
            cells = [cell.strip() for cell in line.strip('|').split('|')]
            if all(re.fullmatch(r':?-+:?', cell) for cell in cells): continue
            if header is None: header = cells; continue
            lines.append('• '+cells[0]+' — '+'; '.join(f'{name}: {value}' for name, value in zip(header[1:], cells[1:])))
            continue
        header = None
        lines.append(re.sub(r'^- ', '• ', line))
    return re.sub(r'\*\*|`', '', '\n'.join(lines))


def parse(path):
    _, front, body = path.read_text(encoding='utf-8').split('---', 2)
    meta = dict(re.findall(r'^(\w+): (.+)$', front, re.M))
    parts = re.split(r'^## (.+?) \{#([a-z][a-z0-9_-]*)\}\s*$', body, flags=re.M)
    sections = [{'key': key, 'title': title.strip(), 'text': plain(text)} for title, key, text in zip(parts[1::3], parts[2::3], parts[3::3])]
    roles = [role.strip() for role in meta['access_roles'].strip('[]').split(',')]
    return meta['code'], {'title': meta['title'], 'owner': meta['owner'], 'review_on': date.fromisoformat(meta['review_on']).isoformat(),
                          'access_roles': roles, 'sections': sections}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--source-revision', help='Verified release commit when publishing from a separate snapshot')
    args = parser.parse_args()
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from apps.api.domains import knowledge as api
    from apps.api.knowledge_models import KnowledgeDocument
    from apps.api.services.knowledge import content_hash
    revision = args.source_revision or 'HEAD'
    verified = subprocess.run(['git', 'rev-parse', '--verify', revision + '^{commit}'], cwd=ROOT, capture_output=True, text=True)
    if verified.returncode:
        parser.error('Source revision must identify an existing commit')
    commit = verified.stdout.strip()
    user = {'id': ACTOR, 'tenant_id': args.tenant, 'roles': ['head']}
    engine = create_engine(os.environ['DATABASE_URL'])
    try:
        for path in sorted(BLOCKS.glob('*.md')):
            code, data = parse(path)
            body = dict(data, source_ref=f'docs/knowledge/blocks/{path.name} @ {commit}', effective_from=date.today().isoformat())
            with Session(engine) as db:
                document = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.tenant_id == args.tenant, KnowledgeDocument.code == code))
                if not document:
                    value = api.CreateInput(code=code, **body)
                    if not args.dry_run: api.create(value, user=user, db=db)
                    print('created' if not args.dry_run else 'would create', code, len(data['sections']), 'sections')
                    continue
                current = api.current(db, document)
                # The source reference and date change on every commit: compare the text only.
                draft = api.values(api.AppendInput(version=document.version, **dict(body, source_ref=current.source_ref, effective_from=current.effective_from.isoformat())))
                if content_hash(draft) == current.content_hash:
                    print('unchanged', code); continue
                if not args.dry_run: api.append(document.id, api.AppendInput(version=document.version, **body), user=user, db=db)
                print('new version' if not args.dry_run else 'would add version', code)
    finally: engine.dispose()


if __name__ == '__main__': main()
