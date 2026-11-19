"""Local subprocess entry point. Input is a PDF on stdin, output is numbered JSON."""
import json
import resource
import sys

MAX_PAGES = 35
MAX_LINES = 800
MAX_CHARS = 80000


def lines(pages):
    result = []
    size = 0
    for page, text in enumerate(pages, 1):
        if page > MAX_PAGES:
            return result, True
        for line, raw in enumerate(text.splitlines(), 1):
            value = raw.strip()
            if not value:
                continue
            if len(result) >= MAX_LINES or size + len(value) > MAX_CHARS or line > 10000:
                return result, True
            result.append({'page': page, 'line': line, 'text': value})
            size += len(value)
    return result, False


def pdf_pages(data):
    import pypdfium2

    # PdfDocument is not a context manager in pypdfium2 4.x: close it explicitly.
    document = pypdfium2.PdfDocument(data)
    try:
        for number in range(min(len(document), MAX_PAGES + 1)):
            if number == MAX_PAGES:
                yield ''
                return
            page = document[number]
            try:
                text = page.get_textpage()
                try:
                    count = text.count_chars()
                    yield text.get_text_range(0, min(count, MAX_CHARS + 1)) if count else ''
                finally:
                    text.close()
            finally:
                page.close()
    finally:
        document.close()


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    data = sys.stdin.buffer.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise SystemExit(1)
    print(json.dumps(lines(pdf_pages(data)), ensure_ascii=True))
