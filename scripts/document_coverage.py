"""Read-only coverage validation. Draft generation never overwrites curated status."""
import argparse
from collections import Counter
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def prompts(root=ROOT):
    items = []
    for path in sorted((root / 'docs/source/slimteam-prompts').glob('*.md')):
        items.extend(re.findall(r'^### Промт (\d+\.\d+) — (.+)$', path.read_text(encoding='utf-8'), re.M))
    return items


def check(root=ROOT):
    expected = [code for code, _ in prompts(root)]
    source_duplicates = [code for code, count in Counter(expected).items() if count > 1]
    document = root / 'docs/implementation-status.md'
    # Version-history rows such as 0.27 are not source prompt IDs (01.1 etc.).
    actual = re.findall(r'^\| ((?!0\.)\d+\.\d+) \|', document.read_text(encoding='utf-8'), re.M)
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    duplicates = sorted(code for code, count in Counter(actual).items() if count > 1)
    if source_duplicates or missing or extra or duplicates:
        raise ValueError(f'Coverage mismatch: source_duplicates={source_duplicates}, missing={missing}, extra={extra}, duplicates={duplicates}')
    return {'source_prompts': len(expected), 'document_rows': len(actual), 'mode': 'read_only_ids_not_implementation_acceptance'}


def draft(destination, root=ROOT):
    destination = Path(destination)
    if destination.resolve() == (root / 'docs/implementation-status.md').resolve():
        raise ValueError('Curated implementation status cannot be a generated draft destination')
    lines = ['# Черновик перечня требований', '', 'Это инвентаризация исходных MD, без вывода о реализации.', '',
             '| ID | Требование | Состояние |', '|---|---|---|']
    lines.extend(f'| {code} | {title} | Требует сверки с кодом |' for code, title in prompts(root))
    # Exclusive creation protects both curated documents and existing drafts.
    with destination.open('x', encoding='utf-8') as handle:
        handle.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--draft', type=Path, help='Create a new source-only draft at a NEW path; default checks curated coverage without writes')
    args = parser.parse_args()
    try:
        if args.draft:
            draft(args.draft)
            print('New source inventory draft created; no implementation statuses inferred')
        else:
            print(check())
    except (ValueError, OSError) as exc:
        parser.exit(1, f'{exc}\n')
