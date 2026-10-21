import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent/'scripts'))
from knowledge_blocks import BLOCKS, parse, plain
from apps.api.domains.knowledge import CreateInput


def test_every_block_instruction_is_a_valid_knowledge_document():
    codes = set()
    for path in sorted(BLOCKS.glob('*.md')):
        code, data = parse(path)
        assert code not in codes; codes.add(code)
        CreateInput(code=code, source_ref='docs/knowledge/blocks/'+path.name, effective_from='2026-10-21', **data)
        assert all('**' not in s['text'] and '|' not in s['text'] for s in data['sections'])
    assert len(codes) == 10


def test_tables_become_lines():
    assert plain('| A | WB |\n|---|---|\n| x | 1 |') == '• x — WB: 1'
