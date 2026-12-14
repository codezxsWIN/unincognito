"""Run the actual SaaS CLI over verified local TLS; never print credentials."""
from datetime import datetime,timedelta,timezone
import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs,urlsplit

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def run():
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder)
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'localhost')])
        cert=(x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(datetime.now(timezone.utc)-timedelta(minutes=1))
            .not_valid_after(datetime.now(timezone.utc)+timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'),x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),critical=False)
            .sign(key,hashes.SHA256()))
        cert_path=root/'certificate.pem';key_path=root/'private-key.pem'
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        origin='https://localhost:'+str(port)
        environment=dict(os.environ,APP_ENV='test',APP_ORIGIN=origin,BILLING_DISABLED='true',
            SESSION_SIGNING_KEY=base64.b64encode(secrets.token_bytes(32)).decode(),
            MASTER_ENCRYPTION_KEY=base64.b64encode(secrets.token_bytes(32)).decode(),PYTHONIOENCODING='utf-8')
        environment['DATABASE_URL']='sqlite:///'+(root/'data'/'tenant-store.sqlite3').as_posix()
        log=root/'server-output.txt'
        with log.open('w',encoding='utf-8') as output:
            process=subprocess.Popen([sys.executable,'-m','unincognito','--data',str(root/'data'),'saas-serve',
                '--port',str(port),'--dev-auth-links','--tls-cert',str(cert_path),'--tls-key',str(key_path)],
                stdout=output,stderr=output,env=environment,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            try:
                context=ssl.create_default_context(cafile=str(cert_path))
                with httpx.Client(base_url=origin,verify=context,trust_env=False,follow_redirects=False,timeout=5) as client:
                    for attempt in range(40):
                        try:
                            if client.get('/health').status_code==200:break
                        except httpx.TransportError:pass
                        if process.poll() is not None:raise RuntimeError('SaaS server exited during TLS smoke test')
                        time.sleep(.2)
                    else:raise RuntimeError('SaaS server did not become healthy')
                    def post(path,values):
                        csrf=client.get('/auth/csrf').json()['csrf']
                        return client.post(path,json=dict(values,csrf=csrf))
                    def action_token(kind):
                        lines=log.read_text(encoding='utf-8')
                        match=re.findall(r'DEV_AUTH_LINK '+kind+r' (\S+)',lines)
                        if not match:raise RuntimeError('Expected development action link was not delivered')
                        return parse_qs(urlsplit(match[-1]).query)['token'][0]
                    password=secrets.token_urlsafe(24)
                    signup=post('/signup',dict(name='TLS smoke tenant',email='operator-smoke@example.org',password=password))
                    assert signup.status_code==202
                    verification=post('/verify-email',dict(token=action_token('verify')))
                    assert verification.status_code==303
                    login=post('/login',dict(email='operator-smoke@example.org',password=password))
                    assert login.status_code==200
                    cookie=next(value for value in login.headers.get_list('set-cookie') if value.startswith('__Host-unincognito='))
                    secure_cookie=all(flag in cookie for flag in ['Secure','HttpOnly','SameSite=lax','Path=/'])
                    assert secure_cookie
                    login_values=login.json();headers={'Authorization':'Bearer '+login_values['access_token']}
                    assert client.get('/api/me',headers=headers).status_code==200
                    assert client.get('/api/me').status_code==401
                    assert client.get('/app').status_code==200
                    provider_key='tvly-synthetic-smoke-'+secrets.token_hex(16)
                    saved_key=client.put('/api/settings/keys/tavily',json={'api_key':provider_key},headers=headers)
                    assert saved_key.status_code==200
                    assert saved_key.json()['masked']=='••••'+provider_key[-4:]
                    status=client.get('/api/settings/keys',headers=headers)
                    assert provider_key not in status.text
                    settings=client.get('/settings/keys');assert settings.status_code==200
                    assert provider_key not in settings.text
                    assert provider_key.encode() not in (root/'data'/'tenant-store.sqlite3').read_bytes()
                    assert client.delete('/api/settings/keys/tavily',headers=headers).status_code==200
                    subject_response=client.post('/api/subjects',headers=headers,json=dict(name='Audit smoke adult',confirm_consent=True,adult=True))
                    assert subject_response.status_code==201
                    from unincognito.tenant_db import Database
                    from unincognito.store import Store
                    smoke_database=Database.local(root/'data')
                    try:
                        smoke_store=Store(root/'data'/'tenants'/'1',tenant_id=1,database=smoke_database)
                        subject=subject_response.json()
                        smoke_store.save_run('audit-smoke',subject['subject_id'],dict(subject_id='anonymized-subject',state='pending',mode='live',
                            consent_sha256=subject['consent_sha256'],graph={'nodes':[],'edges':[]},evidence=[]))
                        exported=client.get('/api/investigations/audit-smoke/export',headers=headers)
                        assert exported.status_code==200 and exported.json()['subject_id']=='anonymized-subject'
                        smoke_store.revoke(subject['subject_id'])
                        assert client.get('/api/investigations/audit-smoke/export',headers=headers).status_code==403
                    finally:smoke_database.engine.dispose()
                    audit_response=client.get('/api/audit',headers=headers)
                    assert audit_response.status_code==200
                    audit_rows=audit_response.json()['events']
                    audit_counts={action:sum(row['action']==action for row in audit_rows) for action in ('login','key_rotated','export_downloaded')}
                    assert audit_counts=={'login':1,'key_rotated':2,'export_downloaded':1}
                    assert all(len(row['ip'])==64 and row['user_agent']=='Other' for row in audit_rows)
                    assert provider_key not in audit_response.text and 'operator-smoke@example.org' not in audit_response.text
                    usage=client.get('/api/usage',headers=headers)
                    assert usage.status_code==200
                    assert usage.json()['scans_limit']==10
                    assert usage.json()['concurrency_limit']==1
                    assert usage.json()['requests_used']==0
                    billing_response=client.get('/api/billing',headers=headers)
                    assert billing_response.status_code==200 and billing_response.json()['enabled'] is False
                    assert client.get('/settings/billing').status_code==200
                    assert client.post('/api/billing/checkout',headers=headers).status_code==503
                    rate_response=None
                    for _ in range(125):
                        response=client.get('/api/me',headers=headers)
                        if response.status_code==429:rate_response=response;break
                    assert rate_response is not None and int(rate_response.headers['retry-after'])>=1
                    assert client.post('/logout',json={'csrf':'invalid'}).status_code==403
                    assert post('/forgot-password',dict(email='operator-smoke@example.org')).status_code==202
                    password=secrets.token_urlsafe(24)
                    reset=post('/reset-password',dict(token=action_token('reset'),password=password))
                    assert reset.status_code==303
                    assert client.get('/api/me',headers=headers).status_code==401
                    login=post('/login',dict(email='operator-smoke@example.org',password=password));assert login.status_code==200
                    values=login.json();headers={'Authorization':'Bearer '+values['access_token']}
                    assert client.post('/logout',json={'csrf':values['csrf']}).status_code==303
                    assert client.get('/api/me',headers=headers).status_code==401
                    receipt=dict(transport='actual HTTPS loopback',tls_certificate_verified=True,
                        signup_http=signup.status_code,verification_http=verification.status_code,
                        login_http=login.status_code,password_reset_http=reset.status_code,
                        authenticated_dashboard_http=200,cookie_only_api_http=401,invalid_csrf_http=403,
                        revoked_bearer_http=401,session_cookie_secure=secure_cookie,
                        key_save_http=saved_key.status_code,key_masked_in_responses=True,
                        plaintext_key_absent_from_database=True,key_remove_http=200,
                        usage_http=usage.status_code,monthly_discovery_requests=usage.json()['requests_used'],
                        audit_http=audit_response.status_code,audit_action_counts=audit_counts,audit_ip_is_digest=True,
                        export_http=exported.status_code,revoked_export_http=403,
                        billing_http=billing_response.status_code,billing_disabled=True,disabled_checkout_http=503,
                        api_rate_limit_http=rate_response.status_code,api_retry_after_present=True,
                        external_email_deliveries=0,discovery_requests=0,child_exit='terminated after smoke')
            finally:
                process.terminate();process.wait(timeout=10)
        return receipt


if __name__=='__main__':
    receipt=run()
    if len(sys.argv)>1:Path(sys.argv[1]).write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt,indent=2))
