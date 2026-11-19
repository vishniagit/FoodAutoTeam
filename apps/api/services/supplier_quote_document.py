"""Local text extraction with a bounded PDF parser and a manual fallback."""
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import sys

from . import supplier_offer_contracts as s
from .supplier_quote_pdf import lines


def extract(attachment):
    records, limited, failure = [], False, None
    if attachment.mime_type == 'text/plain':
        records, limited = lines([attachment.data.decode('utf-8-sig')])
    elif find_spec('pypdfium2') is None:
        failure = 'Текст из PDF не извлечён: на сервере нет модуля разбора PDF. Введите КП вручную'
    else:
        try:
            output = subprocess.run(
                [sys.executable, '-P', str(Path(__file__).with_name('supplier_quote_pdf.py'))],
                input=attachment.data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONPATH': os.environ.get('PYTHONPATH', '')},
                check=True, timeout=7,
            )
            records, limited = json.loads(output.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            failure = 'Не удалось прочитать PDF локально. Заполните КП вручную.'
    if failure:
        status, reason = 'unavailable', failure
    elif limited:
        status, reason = 'limited', 'Достигнут предел разбора. Проверьте оставшиеся страницы и внесите данные вручную.'
    elif not records:
        status, reason = 'empty', 'В документе нет текстового слоя. Заполните поля вручную по оригиналу.'
    else:
        status, reason = 'text', None
    return s.SupplierQuoteDocument(attachment_id=attachment.id, file_name=attachment.file_name, mime_type=attachment.mime_type,
                      sha256=attachment.sha256, lines=records, status=status, reason=reason)
