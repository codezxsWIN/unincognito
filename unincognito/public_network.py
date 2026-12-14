"""Pin outbound sockets to checked public DNS answers; preserve Host and TLS SNI."""
import asyncio
import ipaddress
import socket
import time

import httpcore
import httpx
from httpcore._backends.auto import AutoBackend


def public_address(value):
    address=ipaddress.ip_address(value)
    if not address.is_global:return False
    if isinstance(address,ipaddress.IPv6Address):
        embedded=address.ipv4_mapped or address.sixtofour
        if embedded and not embedded.is_global:return False
        if address.teredo and any(not ip.is_global for ip in address.teredo):return False
        if address in ipaddress.ip_network('64:ff9b::/96') and not ipaddress.IPv4Address(int(address)&0xffffffff).is_global:return False
    return True


class PublicBackend(AutoBackend):
    async def connect_tcp(self,host,port,timeout=None,local_address=None,socket_options=None):
        if port not in (80,443):raise httpcore.ConnectError('Non-web port refused')
        started=time.monotonic()
        try:
            answers=await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host,port,type=socket.SOCK_STREAM),timeout)
        except asyncio.TimeoutError:raise httpcore.ConnectTimeout('Public DNS resolution timed out') from None
        except OSError:raise httpcore.ConnectError('Public DNS resolution failed') from None
        addresses=list(dict.fromkeys(answer[4][0] for answer in answers))
        if not addresses or any(not public_address(address) for address in addresses):
            raise httpcore.ConnectError('Non-public DNS answer refused')
        failure=None
        for address in addresses:
            remaining=None if timeout is None else timeout-(time.monotonic()-started)
            if remaining is not None and remaining<=0:raise httpcore.ConnectTimeout('Public connection timed out')
            try:
                # Connect to the literal validated address. A second hostname
                # lookup cannot redirect the socket to loopback/metadata hosts.
                # httpcore retains the original origin for Host and start_tls.
                return await super().connect_tcp(address,port,remaining,local_address,socket_options)
            except (httpcore.ConnectError,httpcore.ConnectTimeout) as exc:failure=exc
        raise failure

    async def connect_unix_socket(self,*args,**kwargs):raise httpcore.ConnectError('Local sockets refused')


def public_transport():
    transport=httpx.AsyncHTTPTransport(trust_env=False,retries=0,
        limits=httpx.Limits(max_connections=8,max_keepalive_connections=4))
    # Backend injection is an httpcore hook, pinned and integration-tested with
    # httpx0.28.1/httpcore1.0.9 in requirements-lock.txt. No insecure fallback.
    transport._pool._network_backend=PublicBackend()
    return transport
