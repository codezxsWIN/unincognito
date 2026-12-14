import importlib.util
import io
import json
import logging
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from unincognito.runtime_logging import SafeJSON
from unincognito.saas import create_app
from unincognito.tenant_db import Database


class DeploymentTests(unittest.TestCase):
    def test_local_smtp_settings_are_loaded_without_executing_or_overriding_environment(self):
        from unincognito.configuration import load_local_env
        from unincognito.email_verification import SmtpSettings
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'UNINCOGNITO_SMTP_TLS':'starttls'},clear=True):
            path=Path(folder)/'.env';path.write_text('UNINCOGNITO_SMTP_HOST=relay.example.org\nUNINCOGNITO_SMTP_FROM=auth@example.org\nUNINCOGNITO_SMTP_TLS=ssl\nUNINCOGNITO_SMTP_PORT=587\nUNINCOGNITO_SMTP_USERNAME=synthetic\nUNINCOGNITO_SMTP_PASSWORD="literal-$(not-a-command)"\n')
            load_local_env(path);settings=SmtpSettings.from_environment()
            self.assertEqual(settings.host,'relay.example.org');self.assertEqual(settings.tls,'starttls');self.assertEqual(settings.password,'literal-$(not-a-command)')
            self.assertNotIn(settings.password,repr(settings))

    def test_settings_generation_is_private_distinct_and_never_overwrites(self):
        spec=importlib.util.spec_from_file_location('init_deploy',Path(__file__).resolve().parents[1]/'scripts'/'init_deploy.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'.env';module.initialize(path,'example.org')
            values=dict(line.split('=',1) for line in path.read_text().splitlines() if line and not line.startswith('#'))
            self.assertNotEqual(values['SESSION_SIGNING_KEY'],values['MASTER_ENCRYPTION_KEY']);self.assertEqual(len(values['POSTGRES_PASSWORD']),64)
            before=path.read_bytes()
            with self.assertRaises(FileExistsError):module.initialize(path,'different.example.org')
            self.assertEqual(path.read_bytes(),before)
            if os.name!='nt':self.assertEqual(path.stat().st_mode&0o777,0o600)
            with self.assertRaises(ValueError):module.initialize(Path(folder)/'bad','example.org\nroot *')

    def test_logging_omits_third_party_messages_traceback_secrets_and_request_values(self):
        formatter=SafeJSON();secret='synthetic-private-key-and-email@example.org'
        record=logging.LogRecord('httpx',logging.ERROR,'unused',1,secret,(),(RuntimeError,RuntimeError(secret),None))
        rendered=formatter.format(record);self.assertNotIn(secret,rendered);self.assertEqual(json.loads(rendered)['error_type'],'RuntimeError')
        record=logging.LogRecord('unincognito.http',logging.INFO,'unused',1,{'event':'http_request','method':'GET','route':'/api/investigations/{id}',
            'status':200,'duration_ms':1,'query':secret,'headers':secret,'url':secret},(),None)
        result=json.loads(formatter.format(record));self.assertEqual(result['route'],'/api/investigations/{id}');self.assertNotIn(secret,json.dumps(result))

    def test_liveness_is_independent_and_readiness_checks_real_dependencies(self):
        with tempfile.TemporaryDirectory() as folder:
            database=Database.local(folder)
            try:
                app=create_app(database,b's'*32,directory=folder,origin='https://app.test',master_key=b'm'*32,deliver=lambda *args:None,enable_workers=False)
                with TestClient(app,base_url='https://app.test') as client:
                    self.assertEqual(client.get('/ready').status_code,200)
                    with patch.object(database.engine,'connect',side_effect=OperationalError('private',{},Exception('private'))):
                        self.assertEqual(client.get('/health').status_code,200);response=client.get('/ready')
                    self.assertEqual(response.status_code,503);self.assertFalse(response.json()['checks']['database']);self.assertNotIn('private',response.text)
            finally:database.engine.dispose()

    def test_ready_is_not_claimed_without_mail_configuration_or_key_vault(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'APP_ENV':'test','MASTER_ENCRYPTION_KEY':'','UNINCOGNITO_SMTP_HOST':'','UNINCOGNITO_SMTP_FROM':''}):
            database=Database.local(folder)
            try:
                app=create_app(database,b's'*32,directory=folder,origin='https://app.test',enable_workers=False)
                with TestClient(app,base_url='https://app.test') as client:response=client.get('/ready')
                self.assertEqual(response.status_code,503);self.assertFalse(response.json()['checks']['auth_delivery_configured']);self.assertFalse(response.json()['checks']['key_vault_configured'])
            finally:database.engine.dispose()


if __name__=='__main__':unittest.main()
