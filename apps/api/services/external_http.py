"""Outbound HTTPS with DNS validation and the connection pinned to the checked IP."""
import ipaddress
import socket
from urllib.parse import urlsplit

import anyio
import httpx


class UnsafeEndpoint(ValueError):
    pass


def https_url(value):
    try:
        split = urlsplit(value)
        url = httpx.URL(value)
        if (split.scheme != 'https' or not url.host or split.username is not None
                or split.password is not None or '#' in value or '\\' in value
                or any(c.isspace() or ord(c) < 32 for c in value) or split.port == 0):
            raise ValueError
        return url
    except (ValueError, httpx.InvalidURL):
        raise UnsafeEndpoint('Укажите HTTPS-адрес без логина, пароля и фрагмента') from None


def public_ip(value):
    ip = ipaddress.ip_address(value)
    if ip.version == 6 and ip.ipv4_mapped is not None:
        return public_ip(str(ip.ipv4_mapped))
    if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip, 'is_site_local', False):
        raise UnsafeEndpoint('Адрес должен вести на публичный сервер')
    if str(ip) == '168.63.129.16' or ip in ipaddress.ip_network('192.88.99.0/24') or (ip.version == 6 and any(
            ip in network for network in (ipaddress.ip_network('64:ff9b::/96'), ipaddress.ip_network('2002::/16')))):
        raise UnsafeEndpoint('Адрес должен вести на публичный сервер')
    return ip


def resolve(url):
    try:
        addresses = socket.getaddrinfo(url.raw_host.decode('ascii'), url.port or 443,
                                       type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        # Reject the entire destination if any candidate is unsafe.
        candidates = list(dict.fromkeys(public_ip(row[4][0]) for row in addresses))
    except (OSError, ValueError):
        raise UnsafeEndpoint('Не удалось подтвердить публичный адрес сервера') from None
    if not candidates:
        raise UnsafeEndpoint('Не удалось подтвердить публичный адрес сервера')
    return candidates


async def checked_address(url):
    return await anyio.to_thread.run_sync(resolve, url, abandon_on_cancel=True)


async def validate(value):
    url = https_url(value)
    try:
        with anyio.fail_after(10):
            await checked_address(url)
    except TimeoutError:
        raise UnsafeEndpoint('Проверка адреса заняла больше 10 секунд') from None
    return str(url)


async def post(endpoint, headers, body, transport, timeout=10):
    with anyio.fail_after(timeout) as budget:
        url = https_url(endpoint)
        addresses = await checked_address(url)
        # Preserve TLS verification/SNI and Host for the original DNS name.
        # The HTTP transport sees an IP as the connection origin and cannot resolve again.
        host = url.raw_host.decode('ascii')
        authority = f'[{host}]' if ':' in host else host
        if url.port is not None:
            authority += f':{url.port}'
        # The transport exposes status without reading a remote body or logging the URL.
        async with transport if transport is not None else httpx.AsyncHTTPTransport(trust_env=False) as client:
            for index, address in enumerate(addresses):
                target = url.copy_with(host=str(public_ip(address)))
                connect_timeout = (budget.deadline - anyio.current_time()) / (len(addresses) - index)
                request = httpx.Request('POST', target, headers={**headers, 'Host': authority}, content=body,
                                        extensions={'sni_hostname': host, 'timeout': {'connect': connect_timeout}})
                try:
                    response = await client.handle_async_request(request)
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    if index == len(addresses) - 1:
                        raise
                    continue
                try:
                    return response.status_code
                finally:
                    await response.aclose()
