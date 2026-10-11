"""Finite deterministic masks. No NER, identity store or anonymity guarantee."""
from dataclasses import dataclass
import re

MAX_TEXT = 32768
CATEGORIES = ('email', 'phone', 'labelled_name', 'labelled_address', 'labelled_order', 'labelled_passport')
PATTERNS = (
    ('email', re.compile(r'(?<![\w.+-])[\w.+-]{1,100}@[\w.-]{1,100}\.[A-Za-zА-Яа-я]{2,20}(?!\w)'), '[EMAIL]'),
    ('phone', re.compile(r'(?<!\w)(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)'), '[PHONE]'),
    ('labelled_name', re.compile(r'(?im)(?P<label>\b(?:фио|ф\.и\.о\.|имя покупателя)\s*:\s*)(?:[А-ЯЁ][а-яё]{1,50})(?:[ \t]+[А-ЯЁ][а-яё]{1,50}){1,2}\b'), '[NAME]'),
    ('labelled_address', re.compile(r'(?im)(?P<label>\b(?:адрес доставки|адрес проживания)\s*:\s*)[^\r\n;]{3,300}'), '[ADDRESS]'),
    ('labelled_order', re.compile(r'(?i)(?P<label>\b(?:номер заказа|заказ)\s*(?:№|номер|:)\s*)[A-Za-zА-Яа-я0-9][A-Za-zА-Яа-я0-9_-]{2,80}\b'), '[ORDER]'),
    ('labelled_passport', re.compile(r'(?i)(?P<label>\bпаспорт\s*(?:серия\s*)?:?\s*)\d{2}[ -]?\d{2}[ \t]*(?:номер\s*)?\d{6}(?!\d)'), '[PASSPORT]'),
)


@dataclass(frozen=True)
class ScrubbedText:
    text: str
    counts: tuple[tuple[str, int], ...]
    data_class: str = 'pd'
    coverage_verified: bool = False
    reversible: bool = False
    algorithm: str = 'finite-labelled-masks-v1'


def scrub(text: str) -> ScrubbedText:
    if type(text) is not str or len(text) > MAX_TEXT or len(text.encode('utf-8')) > MAX_TEXT * 4:
        raise ValueError('Text must be bounded Unicode text')
    counts = []
    for category, pattern, replacement in PATTERNS:
        def replace(match, mask=replacement):
            return match.groupdict().get('label', '') + mask
        text, count = pattern.subn(replace, text)
        counts.append((category, count))
    return ScrubbedText(text=text, counts=tuple(counts))
