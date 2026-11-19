"""Bounded public HTML reader for PP1. DNS is validated and pinned on every hop."""

import asyncio
import hashlib
import ipaddress
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from ..models import now
from .discovery_contracts import public_url
from .supplier_research_contracts import SupplierPage, SourceKind, SourceStatus

MAX_BYTES = 256_000
MAX_TEXT = 12_000
PAGE_TIMEOUT = 7
REGISTRIES = ('nalog.gov.ru', 'fsa.gov.ru', 'gov.by', 'gov.kz', 'gov.kg', 'gov.am', 'eaeunion.org')
DIRECTORIES = ('list-org.com', 'rusprofile.ru', 'checko.ru', '2gis.ru', 'spark-interfax.ru')
BLOCKED_DOMAINS = ('wildberries.ru', 'wb.ru', 'wbxstatic.ru', 'ozon.ru', 'ozon.com', 'market.yandex.ru',
                   'partner.market.yandex.ru', 'pokupki.market.yandex.ru')


def under(host, domains):
    return any(host == domain or host.endswith('.' + domain) for domain in domains)


def source_kind(url) -> SourceKind:
    host = (urlsplit(url).hostname or '').rstrip('.')
    if under(host, REGISTRIES):
        return 'registry'
    if under(host, DIRECTORIES):
        return 'directory'
    return 'other'


def address(url):
    value = public_url(url)
    if len(value) > 1000 or under(urlsplit(value).hostname.rstrip('.'), BLOCKED_DOMAINS):
        raise ValueError('Адрес источника недоступен')
    return value


async def public_ip(host):
    records = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = {ipaddress.ip_address(record[4][0]) for record in records}
    if not addresses or any(
        not ip.is_global or ip.is_multicast or getattr(ip, 'ipv4_mapped', None) is not None
        for ip in addresses
    ):
        raise ValueError('Непубличный адрес источника')
    return str(min(addresses, key=lambda ip: (ip.version, int(ip))))


class VisibleText(HTMLParser):
    hidden = {'script', 'style', 'noscript', 'template', 'svg'}
    blocks = {'p', 'div', 'br', 'li', 'td', 'th', 'tr', 'section', 'article', 'h1', 'h2', 'h3', 'title'}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = []

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.skip.append(tag)
        elif tag in self.blocks and not self.skip:
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if self.skip and tag == self.skip[-1]:
            self.skip.pop()
        elif tag in self.blocks and not self.skip:
            self.parts.append(' ')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def visible_text(content):
    parser = VisibleText()
    parser.feed(content)
    parser.close()
    return ' '.join(''.join(parser.parts).split())[:MAX_TEXT]


@dataclass
class OpeningBudget:
    remaining: int
    used: int = 0

    def take(self):
        if self.remaining <= 0:
            return False
        self.remaining -= 1
        self.used += 1
        return True


async def read_page(key, url, title, budget: OpeningBudget):
    current = url
    status: SourceStatus = 'unavailable'
    try:
        async with asyncio.timeout(PAGE_TIMEOUT):
            # Per page (including cookies and connections), proxy env never applies.
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=PAGE_TIMEOUT,
                                         headers={'Accept': 'text/html', 'Accept-Encoding': 'identity', 'Connection': 'close',
                                                  'User-Agent': 'SlimTeamSupplierResearch/1.0'}) as client:
                for _ in range(3):
                    current = address(current)
                    parsed = httpx.URL(current)
                    host = parsed.raw_host.decode()
                    ip = await public_ip(host)
                    if not budget.take():
                        break
                    target = parsed.copy_with(host=ip)
                    client.cookies.clear()
                    async with client.stream('GET', target, headers={'Host': host},
                                             extensions={'sni_hostname': host}) as response:
                        if response.status_code in (301, 302, 303, 307, 308) and response.headers.get('location'):
                            current = urljoin(current, response.headers['location'])
                            continue
                        if response.status_code != 200:
                            break
                        media = response.headers.get('content-type', '').split(';')[0].strip().lower()
                        encoding = response.headers.get('content-encoding', 'identity').lower()
                        if media not in ('text/html', 'application/xhtml+xml') or encoding != 'identity':
                            status = 'unsupported'
                            break
                        data = bytearray()
                        async for chunk in response.aiter_raw():
                            data.extend(chunk[:MAX_BYTES - len(data)])
                            if len(data) >= MAX_BYTES:
                                break
                        charset = response.encoding or 'utf-8'
                        # Common older Russian manufacturer sites declare encoding in HTML.
                        match = re.search(rb'charset\s*=\s*["\']?([a-zA-Z0-9_-]+)', data[:2048], re.I)
                        if charset == 'utf-8' and match:
                            charset = match[1].decode('ascii')
                        try:
                            html = data.decode(charset, errors='replace')
                        except LookupError:
                            html = data.decode('utf-8', errors='replace')
                        text = visible_text(html)
                        if len(text) >= 15:
                            return SupplierPage(key=key, requested_url=url, url=current, title=title, status='opened',
                                        kind=source_kind(current), retrieved_at=now().isoformat(), text=text,
                                        content_hash=hashlib.sha256(text.encode()).hexdigest())
                        break
    except TimeoutError:
        status = 'timeout'
    except (ValueError, httpx.InvalidURL):
        status = 'blocked'
    except (OSError, httpx.HTTPError):
        pass
    return SupplierPage(key=key, requested_url=url, url=None, title=title, status=status,
                kind=source_kind_for_failure(current, url), retrieved_at=now().isoformat())


def source_kind_for_failure(current, original):
    try:
        return source_kind(current)
    except ValueError:
        return source_kind(original)
