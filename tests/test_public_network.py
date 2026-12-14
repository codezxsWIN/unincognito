import asyncio
import socket
import unittest
from unittest.mock import AsyncMock,patch

import httpcore
import httpx

from unincognito.public_network import PublicBackend,public_transport,public_address


def answer(ip):return [(socket.AF_INET,socket.SOCK_STREAM,6,'',(ip,443))]


class PublicNetworkTests(unittest.TestCase):
    def test_rebinding_to_private_address_is_refused_before_any_connection(self):
        async def check():
            with patch('socket.getaddrinfo',return_value=answer('127.0.0.1')),patch('httpcore._backends.auto.AutoBackend.connect_tcp',new_callable=AsyncMock) as connect:
                async with httpx.AsyncClient(transport=public_transport(),trust_env=False) as client:
                    with self.assertRaises(httpx.ConnectError):await client.get('https://published.example.org/')
                connect.assert_not_called()
        asyncio.run(check())

    def test_validated_ip_is_used_while_host_header_and_tls_name_are_preserved(self):
        class Stream:
            def __init__(self):self.writes=[];self.server_name=None;self.reads=0
            async def write(self,data,timeout=None):self.writes.append(data)
            async def read(self,max_bytes,timeout=None):
                self.reads+=1
                return b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok' if self.reads==1 else b''
            async def start_tls(self,ssl_context,server_hostname=None,timeout=None):self.server_name=server_hostname;return self
            async def aclose(self):pass
            def get_extra_info(self,name):return None
        stream=Stream()
        async def check():
            with patch('socket.getaddrinfo',return_value=answer('93.184.215.14')),patch('httpcore._backends.auto.AutoBackend.connect_tcp',new_callable=AsyncMock,return_value=stream) as connect:
                async with httpx.AsyncClient(transport=public_transport(),trust_env=False) as client:response=await client.get('https://published.example.org/path')
                self.assertEqual(response.text,'ok');self.assertEqual(connect.call_args.args[0],'93.184.215.14')
                self.assertEqual(stream.server_name,'published.example.org');self.assertIn(b'Host: published.example.org',b''.join(stream.writes))
        asyncio.run(check())

    def test_mixed_answers_non_web_ports_local_sockets_and_translated_private_ips_are_rejected(self):
        for ip in ('127.0.0.1','10.0.0.1','169.254.169.254','::1','::ffff:127.0.0.1','64:ff9b::7f00:1','2002:7f00:1::1'):
            with self.subTest(ip=ip):self.assertFalse(public_address(ip))
        async def check():
            backend=PublicBackend()
            with patch('socket.getaddrinfo',return_value=answer('93.184.215.14')+answer('10.0.0.1')):
                with self.assertRaises(httpcore.ConnectError):await backend.connect_tcp('published.example.org',443)
            with self.assertRaises(httpcore.ConnectError):await backend.connect_tcp('published.example.org',22)
            with self.assertRaises(httpcore.ConnectError):await backend.connect_unix_socket('/var/run/docker.sock')
        asyncio.run(check())


if __name__=='__main__':unittest.main()
