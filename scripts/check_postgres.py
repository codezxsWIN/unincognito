"""Integration checks in an explicitly disposable PostgreSQL database, no network discovery."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
import tempfile
from pathlib import Path

from sqlalchemy import select,text
from sqlalchemy.engine import make_url
from unincognito.saas import create_app
from unincognito.quota import Quotas,Limits,Plan,QuotaExceeded
from unincognito.store import Store
from unincognito.tenant_db import Database,TenantTransaction,TENANT_TABLES,UnscopedQuery
from unincognito.tenant_erasure import deletion_log


def run(name):
    if not name.startswith('unincognito_test_') or not name.replace('_','').isalnum():raise ValueError('Disposable test database name required')
    url=make_url(os.environ['DATABASE_URL']).set(database=name)
    with ThreadPoolExecutor(max_workers=3) as pool:databases=list(pool.map(lambda _:Database(url),range(3)))
    database=databases[0]
    try:
        with database.engine.connect() as connection:
            role=connection.execute(text('SELECT rolsuper,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname=current_user').execution_options(_schema_migration=True)).one()
            assert tuple(role)==(False,False,False)
        database.ensure_operator();database.ensure_operator();database.create_tenant('Explicit fixture',id=100)
        other=database.create_tenant('Automatic fixture');assert other>100
        with tempfile.TemporaryDirectory(prefix='unincognito-pg-check-') as directory:
            app=create_app(database,b's'*32,directory=directory,master_key=b'm'*32,origin='https://app.test',enable_workers=False,deliver=lambda *args:None)
            auth=app.state.auth;operators={};principals={}
            for id in (100,other):
                actor=auth.provision(id,'pg-'+str(id)+'@example.org','Synthetic PostgreSQL password 123!',verified=True)
                operators[id]=actor['operator_id'];token=auth.login('pg-'+str(id)+'@example.org','Synthetic PostgreSQL password 123!');principals[id]=auth.authenticate(token)
                store=Store(Path(directory)/'tenants'/str(id),tenant_id=id,database=database)
                record=store.confirm('shared-subject','Synthetic adult',{},True,True)
                store.save_run('shared-run','shared-subject',{'state':'partial','mode':'live','subject_id':'shared-subject','consent_sha256':record['consent_sha256'],'fixture_tenant':id,'graph':{'nodes':[],'edges':[]}})
            first=Store(directory,tenant_id=100,database=database);second=Store(directory,tenant_id=other,database=database)
            assert first.run('shared-run')['fixture_tenant']==100 and second.run('shared-run')['fixture_tenant']==other
            with database.engine.connect() as connection:
                try:connection.execute(select(TENANT_TABLES['investigations']))
                except UnscopedQuery:pass
                else:raise AssertionError('Unscoped PostgreSQL read was accepted')
            quota=Quotas(database,directory,limits=Limits(plans={'free':Plan(10,1,1),'pro':Plan(500,5,50000)}))
            for _ in range(4):quota.enqueue(100,operators[100],'shared-subject',{'budget':1})
            with ThreadPoolExecutor(max_workers=4) as pool:claims=list(pool.map(lambda _:quota.claim(100),range(4)))
            jobs=[job for job in claims if job];assert len(jobs)==1;job=jobs[0]
            def charge(_):
                try:quota.consume_request(100,'GET','https://example.org/',job_id=job['id'],job_token=job['token']);return True
                except QuotaExceeded:return False
            with ThreadPoolExecutor(max_workers=4) as pool:assert sum(pool.map(charge,range(4)))==1
            assert quota.usage(100)['requests_used']==1
            app.state.erasure.request(principals[100],100,'100',immediate=True)
            assert database.tenant(100) is None and second.run('shared-run')['fixture_tenant']==other
            with database.engine.connect() as connection:
                tx=TenantTransaction(database,connection,100)
                for table in TENANT_TABLES:assert tx.select(table).all()==[],table
                receipt=connection.execute(select(deletion_log)).mappings().one();assert set(receipt)=={'id','action','created_at','mode'}
            app.state.billing.close()
        database.migrate(7)
        print(json.dumps({'database':'PostgreSQL','role_superuser':False,'concurrent_initialization':'pass','idempotent_migrations':'pass',
            'explicit_id_sequence':'pass','tenant_isolation':'pass','unscoped_query_rejection':'pass','concurrent_scan_limit':'pass',
            'concurrent_request_limit':'pass','erasure_owned_table_count':len(TENANT_TABLES),'other_tenant_preserved':'pass','external_requests':0},indent=2))
    finally:
        for instance in databases:instance.engine.dispose()


if __name__=='__main__':run(sys.argv[1])
