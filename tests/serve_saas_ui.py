"""Isolated browser-test server. Synthetic transport only; never used by saas-serve."""
import argparse
from datetime import datetime,timedelta,timezone
import ipaddress
import hmac
import json
from pathlib import Path
import secrets
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import uvicorn

from unincognito.billing import Settings
from unincognito.quota import Limits,Plan
from unincognito.saas import create_app
from unincognito.tenant_db import Database


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',required=True);parser.add_argument('--port',type=int,required=True)
    args=parser.parse_args();root=Path(args.root);root.mkdir(parents=True,exist_ok=True)
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'localhost')])
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(timezone.utc)-timedelta(minutes=1)).not_valid_after(datetime.now(timezone.utc)+timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'),x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),critical=False)
        .sign(key,hashes.SHA256()))
    certificate=root/'certificate.pem';private_key=root/'private-key.pem'
    certificate.write_bytes(cert.public_bytes(serialization.Encoding.PEM));private_key.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    database=Database.local(root/'data')
    def deliver(email,kind,token):
        (root/'action.json').write_text(json.dumps(dict(kind=kind,token=token)),encoding='utf-8')
        if database.tenant(999) is None:
            database.create_tenant('Synthetic platform admin',id=999)
            app.state.auth.provision(999,'ui-platform@example.org','Synthetic UI password 123!',role='platform_admin',verified=True)
    app=create_app(database,secrets.token_bytes(32),master_key=secrets.token_bytes(32),directory=root/'data',
        origin='https://localhost:'+str(args.port),deliver=deliver,billing_settings=Settings(),
        limits=Limits(plans={'free':Plan(10,1,40),'pro':Plan(500,5,100)}))
    original_form_check=app.state.auth.check_form_token
    paths=[]
    @app.middleware('http')
    async def trace_paths(request,call_next):
        paths.append(request.method+' '+request.url.path)
        (root/'request-paths.json').write_text(json.dumps(paths))
        return await call_next(request)
    def check_form(cookie,submitted):
        valid=False;cookie_valid=False
        try:app.state.auth.unsign('form',submitted);valid=True
        except Exception:pass
        try:app.state.auth.unsign('form',cookie);cookie_valid=True
        except Exception:pass
        (root/'csrf-check.json').write_text(json.dumps(dict(cookie_present=bool(cookie),submitted_present=bool(submitted),
            matches=isinstance(cookie,str) and isinstance(submitted,str) and hmac.compare_digest(cookie,submitted),signed_form_valid=valid,signed_cookie_valid=cookie_valid)))
        return original_form_check(cookie,submitted)
    app.state.auth.check_form_token=check_form
    original=app.state.engines.create
    class SyntheticClock(dict):
        def get(self,*args):return 0  # No vendor traffic; fixture responses need no real-domain wait.
    def create(*args,**kwargs):
        engine=original(*args,**kwargs)
        async def request(method,url,headers,body,timeout):
            parsed=urlsplit(url)
            if parsed.hostname=='api.tavily.com':
                query=json.loads(body)['query']
                results=([dict(url='https://published.example.org/about',title='Synthetic public contact',
                    content='Published contact subject@example.org in TestTown, find @branch_one.',score=.95)]
                    if 'subject@example.org' in query else [])
                return 200,{'content-type':'application/json'},json.dumps({'results':results}).encode()
            if url=='https://published.example.org/about':
                return 200,{'content-type':'text/html'},b'<html><p>Published contact subject@example.org in TestTown. Find @branch_one.</p></html>'
            return 404,{'content-type':'text/plain'},b'Synthetic response: not found'
        engine.net._request=request;engine.net.last=SyntheticClock()
        result=engine.result
        def labelled():return dict(result(),synthetic=True,test_transport='Synthetic HTTP responses; zero external discovery requests')
        engine.result=labelled
        run=engine.run
        def labelled_run():return dict(run(),synthetic=True,test_transport='Synthetic HTTP responses; zero external discovery requests')
        engine.run=labelled_run;return engine
    app.state.engines.create=create
    # This replaces DNS validation only in this standalone synthetic test server.
    import unincognito.net
    unincognito.net.check_public=lambda url:None
    uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False,log_level='warning',ssl_certfile=str(certificate),ssl_keyfile=str(private_key))


if __name__=='__main__':main()
