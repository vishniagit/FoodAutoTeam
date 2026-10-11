import pytest
from scripts.document_coverage import check, draft


def fixture(tmp_path):
    source = tmp_path/'docs/source/slimteam-prompts'; source.mkdir(parents=True)
    (source/'01_foundation.md').write_text('### Промт 01.1 — Основа\n### Промт 01.2 — Интерфейс\n', encoding='utf-8')
    document = tmp_path/'docs/implementation-status.md'
    document.write_text('# Curated\n| 01.1 | Reviewed | Partial |\n| 01.2 | Reviewed | Partial |\n\n## Current evidence\n| 0.27 | Historical version |\nDo not overwrite.\n', encoding='utf-8')
    return document


def test_default_check_preserves_entire_curated_document(tmp_path):
    document = fixture(tmp_path); before = document.read_bytes()
    assert check(tmp_path)['document_rows'] == 2
    assert document.read_bytes() == before


def test_draft_cannot_replace_curated_document_or_existing_file(tmp_path):
    document = fixture(tmp_path); before = document.read_bytes()
    with pytest.raises(ValueError): draft(document, tmp_path)
    other = tmp_path/'review.md'; other.write_text('existing review', encoding='utf-8')
    with pytest.raises(FileExistsError): draft(other, tmp_path)
    assert document.read_bytes() == before and other.read_text(encoding='utf-8') == 'existing review'


def test_check_reports_missing_extra_and_duplicate_rows_without_writes(tmp_path):
    document = fixture(tmp_path)
    document.write_text('| 01.1 | One |\n| 01.1 | Duplicate |\n| 99.1 | Extra |\n', encoding='utf-8')
    before = document.read_bytes()
    with pytest.raises(ValueError, match=r"missing=\['01.2'\].*extra=\['99.1'\].*duplicates=\['01.1'\]"):
        check(tmp_path)
    assert document.read_bytes() == before


def test_new_draft_inventories_sources_without_claiming_implementation(tmp_path):
    fixture(tmp_path); target = tmp_path/'new-draft.md'
    draft(target, tmp_path)
    content = target.read_text(encoding='utf-8')
    assert '| 01.1 | Основа | Требует сверки с кодом |' in content
    assert 'Реализовано' not in content
