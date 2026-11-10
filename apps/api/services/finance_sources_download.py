"""Read-only Google workbook downloads with a fixed provider and bounded streaming."""
import hashlib
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import httpx

MAX_BYTES = 64 * 1024 * 1024
MAX_SECONDS = 90
DOCUMENT = re.compile(r'^/spreadsheets/d/([A-Za-z0-9_-]{10,120})(?:/(?:edit|view|export|copy|preview))?/?$')


class SourceDownloadError(ValueError):
    def __init__(self, code, retry_after=None):
        self.code = code
        self.retry_after = retry_after
        super().__init__(code)


def google_document(value):
    try:
        parts = urlsplit(value.strip())
        match = DOCUMENT.fullmatch(parts.path)
        if parts.scheme != 'https' or parts.hostname != 'docs.google.com' or parts.port not in (None, 443) or parts.username or parts.password or not match:
            raise ValueError()
        if len(value) > 2000 or any(c.isspace() or ord(c) < 32 for c in value) or '\\' in value:
            raise ValueError()
    except (ValueError, AttributeError):
        raise SourceDownloadError('invalid_google_url') from None
    return match[1], 'https://docs.google.com/spreadsheets/d/' + match[1] + '/edit'


def allowed_download(url):
    try:
        p = urlsplit(url)
        host = p.hostname or ''
        return p.scheme == 'https' and not p.username and not p.password and p.port in (None, 443) and (
            host == 'docs.google.com' or bool(re.fullmatch(r'[a-z0-9-]+\.googleusercontent\.com', host))) and not any(
                c.isspace() or ord(c) < 32 for c in url) and '\\' not in url
    except ValueError:
        return False


def download(document_id, target, *, transport=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,120}', document_id):
        raise SourceDownloadError('invalid_google_url')
    url = 'https://docs.google.com/spreadsheets/d/' + document_id + '/export?format=xlsx'
    deadline = time.monotonic() + MAX_SECONDS
    try:
        with httpx.Client(timeout=httpx.Timeout(30, connect=10), follow_redirects=False, trust_env=False, transport=transport) as client:
            for _ in range(4):
                if time.monotonic() >= deadline: raise SourceDownloadError('source_timeout')
                if not allowed_download(url):
                    raise SourceDownloadError('unsafe_redirect')
                with client.stream('GET', url, headers={'Accept': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get('location', '')
                        url = urljoin(url, location)
                        if urlsplit(url).hostname in ('accounts.google.com', 'consent.google.com'):
                            raise SourceDownloadError('source_access_required')
                        if not location or not allowed_download(url):
                            raise SourceDownloadError('unsafe_redirect')
                        continue
                    if response.status_code in (401, 403, 404):
                        raise SourceDownloadError('source_access_required')
                    if response.status_code == 429:
                        try: delay = min(86400, max(15, int(response.headers.get('retry-after', '60'))))
                        except ValueError: delay = 60
                        raise SourceDownloadError('source_rate_limit', delay)
                    if response.status_code != 200:
                        raise SourceDownloadError('source_http_error')
                    content_type = response.headers.get('content-type', '').split(';')[0].lower()
                    if content_type in ('text/html', 'application/xhtml+xml'):
                        raise SourceDownloadError('source_access_required')
                    length = response.headers.get('content-length')
                    if length and length.isdigit() and int(length) > MAX_BYTES:
                        raise SourceDownloadError('source_too_large')
                    digest = hashlib.sha256(); size = 0; first = b''
                    with Path(target).open('wb') as file:
                        for block in response.iter_bytes(65536):
                            if time.monotonic() >= deadline: raise SourceDownloadError('source_timeout')
                            size += len(block)
                            if size > MAX_BYTES:
                                raise SourceDownloadError('source_too_large')
                            if len(first) < 4: first += block[:4-len(first)]
                            digest.update(block); file.write(block)
                    if first != b'PK\x03\x04':
                        raise SourceDownloadError('invalid_workbook')
                    return {'raw_hash': digest.hexdigest(), 'bytes': size}
            raise SourceDownloadError('redirect_limit')
    except httpx.TimeoutException:
        raise SourceDownloadError('source_timeout') from None
    except httpx.HTTPError:
        raise SourceDownloadError('source_network_error') from None
