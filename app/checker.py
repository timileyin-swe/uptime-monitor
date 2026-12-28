"""Check one website. No database code lives here, so it is easy to test."""
import ipaddress
import socket
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class Result:
    ok: bool
    status_code: int | None = None
    response_ms: int | None = None
    error: str | None = None


def is_public_address(value):
    address = ipaddress.ip_address(value.split('%')[0])
    address = getattr(address, 'ipv4_mapped', None) or address
    return address.is_global and not address.is_multicast


def resolves_to_public(host):
    """Refuse internal addresses, so the service cannot probe its own network."""
    addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    return all(is_public_address(address) for address in addresses)


def check_url(client, url, timeout, allow_private=False):
    """Return a Result for every outcome instead of raising."""
    try:
        if not allow_private and not resolves_to_public(urlsplit(url).hostname):
            return Result(ok=False, error='blocked address')
        started = time.perf_counter()
        # Streaming reads the headers only, never a large response body.
        with client.stream('GET', url, timeout=timeout) as response:
            elapsed = round((time.perf_counter() - started) * 1000)
            ok = response.status_code < 400
            return Result(ok, response.status_code, elapsed,
                          None if ok else f'HTTP {response.status_code}')
    except (socket.gaierror, UnicodeError):
        return Result(ok=False, error='host not found')
    except httpx.TimeoutException:
        return Result(ok=False, error='timed out')
    except (httpx.HTTPError, httpx.InvalidURL):
        return Result(ok=False, error='connection failed')
