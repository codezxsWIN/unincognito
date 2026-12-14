import ast
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError

from unincognito.email_audits import EmailAudits
from unincognito.migrate_storage import import_legacy
from unincognito.runtime import exclusive_server
from unincognito.store import Store
from unincognito.tenant_db import Database, TENANT_TABLES, UnscopedQuery, metadata


class TenantStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.database = Database.local(self.root)
        self.addCleanup(self.database.engine.dispose)
        self.ids = [self.database.create_tenant('Tenant A','a@example.org'),
                    self.database.create_tenant('Tenant B','b@example.org')]
        self.a,self.b = [Store(self.root,tenant_id=id,database=self.database) for id in self.ids]
        for store in (self.a,self.b):
            store.confirm('same-subject',f'Tenant {store.tenant_id}',{},True,True,self_owned=True)

    def result(self, marker):
        return dict(subject_id='same-subject',state='partial',mode='offline',
                    consent_sha256=self.a.subject('same-subject')['consent_sha256'],
                    graph=dict(nodes=[dict(url='https://example.org',kind='public_page',marker=marker)],
                               edges=[dict(source='seed',target='page',marker=marker)]),
                    evidence=[dict(quote=marker)],coverage_matrix=[dict(result='unknown',reason=marker)])

    def test_colliding_subject_and_investigation_ids_are_isolated(self):
        for store,marker in ((self.a,'A'),(self.b,'B')):
            store.save_run('same-run','same-subject',self.result(marker))
        for store,marker in ((self.a,'A'),(self.b,'B')):
            self.assertEqual(store.run('same-run')['evidence'][0]['quote'],marker)
            self.assertEqual([r['id'] for r in store.runs()],['same-run'])
            self.assertEqual(len(store.subjects()),1)
            for name in ('evidence','graph_nodes','graph_edges','coverage'):
                with store.connect() as tx:
                    rows=tx.select(name).mappings().all()
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]['tenant_id'],store.tenant_id)
                self.assertIn(marker,json.loads(rows[0]['record']).values())

    def test_missing_foreign_tenant_run_is_not_read_or_mutated(self):
        self.b.save_run('b-only','same-subject',self.result('B'))
        self.assertIsNone(self.a.run('b-only'))
        self.assertEqual(self.a.runs(),[])
        with self.a.connect() as tx:
            self.assertEqual(tx.update('investigations',{'result':'changed'},{'id':'b-only'}).rowcount,0)
            self.assertEqual(tx.delete('investigations',{'id':'b-only'}).rowcount,0)
        self.assertEqual(self.b.run('b-only')['evidence'][0]['quote'],'B')

    def test_foreign_parent_is_rejected_by_composite_foreign_key(self):
        self.b.save_run('b-only','same-subject',self.result('B'))
        for name in ('evidence','graph_nodes','graph_edges','coverage'):
            with self.subTest(table=name),self.assertRaises(IntegrityError):
                with self.a.connect() as tx:
                    tx.insert(name,dict(id=0,investigation_id='b-only',record='{}'))

    def test_scoped_writes_cannot_override_owner_or_move_rows(self):
        with self.a.connect() as tx:
            with self.assertRaises(PermissionError):
                tx.insert('subjects',dict(tenant_id=self.b.tenant_id,id='injected',record='{}'))
            with self.assertRaises(PermissionError):
                tx.update('subjects',{'tenant_id':self.b.tenant_id},{'id':'same-subject'})
            with self.assertRaises(PermissionError):
                tx.upsert('subjects',dict(id='same-subject',record='{}'),update=['tenant_id'])
        self.assertEqual(self.b.subject('same-subject')['name'],f'Tenant {self.b.tenant_id}')

    def test_every_tenant_table_rejects_unscoped_sqlalchemy_queries(self):
        for name,table in TENANT_TABLES.items():
            for query in (select(table),table.update().values(tenant_id=999),table.delete(),table.insert()):
                with self.subTest(table=name,statement=type(query).__name__),self.assertRaises(UnscopedQuery):
                    with self.database.engine.begin() as connection:
                        connection.execute(query)

    def test_raw_and_driver_sql_are_rejected(self):
        with self.database.engine.connect() as connection:
            with self.assertRaises(UnscopedQuery):connection.execute(text('SELECT * FROM subjects'))
            with self.assertRaises(UnscopedQuery):connection.exec_driver_sql('SELECT * FROM subjects')

    def test_guard_applies_owner_even_when_a_caller_omits_the_predicate(self):
        table=TENANT_TABLES['subjects']
        with self.database.engine.begin() as connection:
            rows=connection.execute(select(table).execution_options(
                tenant_id=self.a.tenant_id,_tenant_scope_applied=True)).mappings().all()
            self.assertEqual({row['tenant_id'] for row in rows},{self.a.tenant_id})
        with self.assertRaises(UnscopedQuery):
            with self.database.engine.begin() as connection:
                connection.execute(table.insert().values(tenant_id=self.b.tenant_id,id='escape',record='{}')
                    .execution_options(tenant_id=self.a.tenant_id,_tenant_scope_applied=True))

    def test_guard_rejects_subquery_and_alias_escape(self):
        table=TENANT_TABLES['subjects']
        alias=table.alias('other_subjects')
        for statement in (select(alias),select(table).where(table.c.id.in_(select(table.c.id)))):
            with self.subTest(statement=str(statement)),self.assertRaises(UnscopedQuery):
                with self.database.engine.begin() as connection:
                    connection.execute(statement.execution_options(tenant_id=self.a.tenant_id,_tenant_scope_applied=True))

    def test_application_store_modules_have_no_direct_sql_escape(self):
        package=Path(__file__).resolve().parents[1]/'unincognito'
        for name in ('store.py','email_audits.py','email_verification.py'):
            tree=ast.parse((package/name).read_text(encoding='utf-8'))
            calls=[node.func.attr for node in ast.walk(tree) if isinstance(node,ast.Call)
                   and isinstance(node.func,ast.Attribute)
                   and node.func.attr in ('execute','executescript','exec_driver_sql','raw_connection')]
            self.assertEqual(calls,[],name)

    def test_all_scoped_tables_have_tenant_foreign_key_and_composite_primary_key(self):
        required={'investigations','evidence','graph_nodes','graph_edges','coverage','consent_records','api_keys'}
        self.assertTrue(required<=TENANT_TABLES.keys())
        for table in TENANT_TABLES.values():
            self.assertIn('tenant_id',table.primary_key.columns)
            self.assertEqual({fk.target_fullname for fk in table.c.tenant_id.foreign_keys}&{'tenants.id'},{'tenants.id'})

    def test_projection_replacement_and_roll_back_are_atomic(self):
        original=self.result('A')
        self.a.save_run('run','same-subject',original)
        broken=self.result('new');broken['coverage_matrix']='invalid'
        with self.assertRaises(ValueError):self.a.save_run('run','same-subject',broken)
        self.assertEqual(self.a.run('run'),original)
        with self.a.connect() as tx:
            self.assertEqual(json.loads(tx.select('evidence',['record']).scalar())['quote'],'A')
        self.a.save_run('run','same-subject',self.result('updated'))
        with self.a.connect() as tx:self.assertEqual(len(tx.select('evidence').all()),1)

    def test_mailbox_audits_are_scoped_even_with_identical_ids(self):
        a,b=[EmailAudits(s,self.root/'receipts') for s in (self.a,self.b)]
        for audits,marker in ((a,'A'),(b,'B')):
            audits.save(dict(audit_id='same-audit',subject_id='same-subject',state='loading',marker=marker))
        a.interrupt_pending()
        with self.b.connect() as tx:
            saved=json.loads(tx.select('email_audits',['record']).scalar())
        self.assertEqual(saved['state'],'loading')
        self.assertEqual(saved['marker'],'B')

    def test_key_rows_and_mailbox_grants_are_tenant_owned(self):
        for store in (self.a,self.b):
            with store.connect() as tx:
                tx.insert('api_keys',dict(provider='tavily',wrapped_dek='synthetic-wrapped',
                    ciphertext=f'synthetic-ciphertext-{store.tenant_id}',last_four='test',created_at='2026-01-01',updated_at='2026-01-01'))
                tx.insert('email_challenges',dict(id='same-challenge',subject_id='same-subject',email='shared@example.org',
                    consent_sha256='a'*64,salt='b'*32,code_hash='c'*64,created_epoch=1000,expires_epoch=2000,
                    delivery_status='verified',attempts=1,verified_epoch=1010))
                tx.insert('verified_emails',dict(subject_id='same-subject',email='shared@example.org',
                    consent_sha256='a'*64,verified_epoch=1010,expires_epoch=2000,challenge_id='same-challenge'))
        with self.a.connect() as tx:
            for name in ('api_keys','email_challenges','verified_emails'):
                rows=tx.select(name).mappings().all()
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]['tenant_id'],self.a.tenant_id)

    def test_nested_same_tenant_transaction_and_tenant_switch(self):
        with self.a.connect():
            self.assertEqual(self.a.subject('same-subject')['id'],'same-subject')
            with self.assertRaises(PermissionError):self.b.subject('same-subject')

    def test_invalid_missing_and_inactive_tenants_fail_closed(self):
        for id in (None,0,-1,True,'1',999):
            with self.subTest(id=id),self.assertRaises((ValueError,PermissionError)):
                Store(self.root,tenant_id=id,database=self.database)
        with self.database.engine.begin() as connection:
            connection.execute(metadata.tables['tenants'].update().where(
                metadata.tables['tenants'].c.id==self.b.tenant_id).values(status='suspended'))
        with self.assertRaises(PermissionError):self.b.subjects()

    def test_interruption_and_consent_changes_do_not_touch_other_tenant(self):
        for store,marker in ((self.a,'A'),(self.b,'B')):
            value=self.result(marker);value['state']='loading'
            store.save_run('same-run','same-subject',value)
        self.a.interrupt_pending_runs()
        self.a.revoke('same-subject')
        self.assertEqual(self.b.run('same-run')['state'],'loading')
        self.assertIsNone(self.b.subject('same-subject')['revoked_at'])


class LegacyMigrationTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.root=Path(folder.name);self.source=self.root/'unincognito.sqlite3'
        self.subject=dict(id='legacy',name='Legacy Adult',adult=True,consent_sha256='a'*64,
                          consent_at='2026-01-01T00:00:00+00:00',context={})
        self.result=dict(subject_id='legacy',state='partial',mode='offline',
            graph=dict(nodes=[{'url':'https://example.org'}],edges=[]),
            evidence=[{'quote':'Original quote'}],coverage_matrix=[{'result':'unknown'}])
        with closing(sqlite3.connect(self.source)) as old, old:
            old.executescript('CREATE TABLE subjects(id TEXT PRIMARY KEY,record TEXT);'
                              'CREATE TABLE runs(id TEXT PRIMARY KEY,subject_id TEXT,created_at TEXT,result TEXT);')
            old.execute('INSERT INTO subjects VALUES (?,?)',('legacy',json.dumps(self.subject)))
            old.execute('INSERT INTO runs VALUES (?,?,?,?)',('run','legacy','2026-01-01',json.dumps(self.result)))
        self.database=Database.local(self.root);self.addCleanup(self.database.engine.dispose)

    def test_import_preserves_source_bytes_and_json_and_is_idempotent(self):
        before=hashlib.sha256(self.source.read_bytes()).hexdigest()
        first=import_legacy(self.database,self.source)
        second=import_legacy(self.database,self.source)
        self.assertFalse(first['already_imported']);self.assertTrue(second['already_imported'])
        self.assertEqual(before,hashlib.sha256(self.source.read_bytes()).hexdigest())
        store=Store(self.root,tenant_id=1,database=self.database)
        self.assertEqual(store.subject('legacy'),self.subject)
        self.assertEqual(store.run('run'),self.result)
        with store.connect() as tx:
            for name in ('evidence','graph_nodes','coverage','consent_records'):
                self.assertEqual(len(tx.select(name).all()),1)
        b=self.database.create_tenant('B')
        self.assertEqual(Store(self.root,tenant_id=b,database=self.database).runs(),[])

    def test_live_legacy_server_prevents_first_import(self):
        with exclusive_server(self.root),self.assertRaisesRegex(RuntimeError,'Another server owns'):
            import_legacy(self.database,self.source)
        self.assertFalse(import_legacy(self.database,self.source)['already_imported'])

    def test_changed_legacy_writer_is_rejected_after_import(self):
        import_legacy(self.database,self.source)
        with closing(sqlite3.connect(self.source)) as old, old:old.execute('UPDATE subjects SET record=?',(json.dumps(dict(self.subject,name='Changed')),))
        with self.assertRaisesRegex(RuntimeError,'Legacy store changed'):import_legacy(self.database,self.source)
        store=Store(self.root,tenant_id=1,database=self.database)
        self.assertEqual(store.subject('legacy')['name'],'Legacy Adult')

    def test_invalid_parent_rolls_back_entire_import_and_can_be_retried(self):
        with closing(sqlite3.connect(self.source)) as old, old:old.execute("UPDATE runs SET subject_id='missing'")
        with self.assertRaises(IntegrityError):import_legacy(self.database,self.source)
        with self.database.scoped(1) as tx:
            self.assertEqual(tx.select('subjects').all(),[])
            self.assertEqual(tx.select('legacy_imports').all(),[])
        with closing(sqlite3.connect(self.source)) as old, old:old.execute("UPDATE runs SET subject_id='legacy'")
        self.assertEqual(import_legacy(self.database,self.source)['counts']['runs'],1)

    def test_cli_store_automatically_imports_existing_local_data(self):
        store=Store(self.root)
        self.addCleanup(store.database.engine.dispose)
        self.assertEqual(store.run('run'),self.result)

    def test_nonempty_expansion_and_mailbox_tables_migrate_with_parent_links(self):
        with closing(sqlite3.connect(self.source)) as old, old:
            old.executescript('CREATE TABLE expansions(run_id TEXT PRIMARY KEY,subject_id TEXT,seed_url TEXT,started_at TEXT,summary TEXT);'
                'CREATE TABLE email_challenges(id TEXT PRIMARY KEY,subject_id TEXT,email TEXT,consent_sha256 TEXT,salt TEXT,code_hash TEXT,created_epoch REAL,expires_epoch REAL,delivery_status TEXT,attempts INTEGER,verified_epoch REAL);'
                'CREATE TABLE verified_emails(subject_id TEXT,email TEXT,consent_sha256 TEXT,verified_epoch REAL,expires_epoch REAL,challenge_id TEXT);'
                'CREATE TABLE email_audits(id TEXT PRIMARY KEY,subject_id TEXT,record TEXT);')
            old.execute('INSERT INTO expansions VALUES (?,?,?,?,?)',('run','legacy','https://example.org','2026-01-01','{}'))
            old.execute('INSERT INTO email_challenges VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                        ('challenge','legacy','owner@example.org','a'*64,'b'*32,'c'*64,1,2,'verified',1,1))
            old.execute('INSERT INTO verified_emails VALUES (?,?,?,?,?,?)',('legacy','owner@example.org','a'*64,1,2,'challenge'))
            old.execute('INSERT INTO email_audits VALUES (?,?,?)',('audit','legacy',json.dumps({'started_at':'2026-01-01','state':'partial'})))
        receipt=import_legacy(self.database,self.source)
        with self.database.scoped(1) as tx:
            for name in ('expansions','email_challenges','verified_emails','email_audits'):
                self.assertEqual(len(tx.select(name).all()),1)
                self.assertEqual(receipt['counts'][name],1)


if __name__=='__main__':unittest.main()
