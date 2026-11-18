"""Deterministic answers for `table_ai_cell` on stands and in browser checks (never used in production).

Reads the facts the real prompt carries, so a stand exercises the same refs, kinds and
checks as Codex would: a valid value of the column's kind, confidence and a reason
without numbers.
"""
import json


def answer(input_text):
    facts = json.loads(input_text[input_text.index('{"rows":'):])
    kind = facts.get('kind', 'custom')
    def value(row):
        if kind == 'classify': return facts['choices'][0]
        if kind == 'tags': return facts['choices'][:min(2, facts.get('max_tags', 3))]
        if kind == 'extract': return {f['key']: None for f in facts['fields']}
        if kind == 'score': return 70
        if kind == 'match_sku': return (row.get('candidates') or facts.get('catalog') or [{'code': None}])[0]['code']
        if kind in ('summarize', 'generate'): return 'Краткая суть строки'
        return 'Краткий ответ' if facts.get('result_type', 'text') == 'text' else None
    items = [{'row_id': r['row_id'], 'value': value(r), 'confidence': 'high' if i % 3 else 'medium',
              'reason': 'Определено по входным колонкам строки'} for i, r in enumerate(facts['rows'])]
    if kind == 'extract':
        # The first text field gets the first word of the input; numbers are never invented.
        for item, row in zip(items, facts['rows']):
            words = ' '.join(str(v) for v in row['input'].values() if v).split()
            first = next((f['key'] for f in facts['fields'] if f.get('type', 'text') == 'text'), None)
            if first and words: item['value'][first] = words[0]
    return {'items': items}
