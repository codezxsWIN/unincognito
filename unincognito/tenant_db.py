"""Tenant-owned persistence shared by the CLI and the SaaS application.

Only TenantTransaction builds application queries against tenant tables. Raw
SQL and unscoped SQLAlchemy statements are rejected by the connection guard.
SQLite is the local backend; PostgreSQL uses the same schema and repository.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import json
from pathlib import Path

from sqlalchemy import (CheckConstraint, Column, Float, ForeignKey,
                        ForeignKeyConstraint, Index, Integer, MetaData, String,
                        Table, Text, create_engine, event, select, text)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.pool import NullPool
from sqlalchemy.sql import visitors
from sqlalchemy.sql.dml import Delete, Insert, Update
from sqlalchemy.sql.elements import TextClause
from sqlalchemy.sql.selectable import Select

from .model import now


metadata = MetaData()
tenants = Table(
    "tenants", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False), Column("email", Text),
    Column("created_at", Text, nullable=False),
    Column("plan", String(40), nullable=False, default="free"),
    Column("status", String(20), nullable=False, default="active"),
    Column("consent_record_ref", Text),
    CheckConstraint("status IN ('active','suspended','deleted')"),
)


def owned_table(name, *columns, subject=False, investigation=False):
    constraints = []
    if subject:
        constraints.append(ForeignKeyConstraint(
            ["tenant_id", "subject_id"], ["subjects.tenant_id", "subjects.id"], ondelete="CASCADE"))
    if investigation:
        constraints.append(ForeignKeyConstraint(
            ["tenant_id", "investigation_id"],
            ["investigations.tenant_id", "investigations.id"], ondelete="CASCADE"))
    table = Table(name, metadata,
                 Column("tenant_id", Integer, ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
                 *columns, *constraints)
    if 'TENANT_TABLES' in globals():
        TENANT_TABLES[name] = table
    return table


subjects = owned_table("subjects", Column("id", Text, primary_key=True), Column("record", Text, nullable=False))
consent_records = owned_table("consent_records", Column("id", Text, primary_key=True),
    Column("subject_id", Text, nullable=False), Column("record", Text, nullable=False), subject=True)
investigations = owned_table("investigations", Column("id", Text, primary_key=True),
    Column("subject_id", Text, nullable=False), Column("created_at", Text, nullable=False),
    Column("result", Text, nullable=False), subject=True)
Index("investigations_by_tenant_subject_time", investigations.c.tenant_id,
      investigations.c.subject_id, investigations.c.created_at)
expansions = owned_table("expansions", Column("run_id", Text, primary_key=True),
    Column("subject_id", Text, nullable=False), Column("seed_url", Text, nullable=False),
    Column("started_at", Text, nullable=False), Column("summary", Text, nullable=False),
    ForeignKeyConstraint(["tenant_id", "run_id"],
                        ["investigations.tenant_id", "investigations.id"], ondelete="CASCADE"), subject=True)
Index("expansion_node_history", expansions.c.tenant_id, expansions.c.subject_id,
      expansions.c.seed_url, expansions.c.started_at)

for name in ("evidence", "graph_nodes", "graph_edges", "coverage"):
    owned_table(name, Column("investigation_id", Text, primary_key=True),
                Column("id", Integer, primary_key=True), Column("record", Text, nullable=False), investigation=True)

email_challenges = owned_table("email_challenges", Column("id", Text, primary_key=True),
    Column("subject_id", Text, nullable=False), Column("email", Text, nullable=False),
    Column("consent_sha256", Text, nullable=False), Column("salt", Text, nullable=False),
    Column("code_hash", Text, nullable=False), Column("created_epoch", Float, nullable=False),
    Column("expires_epoch", Float, nullable=False), Column("delivery_status", Text, nullable=False),
    Column("attempts", Integer, nullable=False), Column("verified_epoch", Float), subject=True)
Index("email_code_rate_limit", email_challenges.c.tenant_id, email_challenges.c.subject_id, email_challenges.c.created_epoch)
Index("email_recipient_rate_limit", email_challenges.c.tenant_id, email_challenges.c.email, email_challenges.c.created_epoch)
verified_emails = owned_table("verified_emails", Column("subject_id", Text, primary_key=True),
    Column("email", Text, primary_key=True), Column("consent_sha256", Text, nullable=False),
    Column("verified_epoch", Float, nullable=False), Column("expires_epoch", Float, nullable=False),
    Column("challenge_id", Text, nullable=False),
    ForeignKeyConstraint(["tenant_id", "challenge_id"],
                        ["email_challenges.tenant_id", "email_challenges.id"], ondelete="CASCADE"), subject=True)
email_audits = owned_table("email_audits", Column("id", Text, primary_key=True),
    Column("subject_id", Text, nullable=False), Column("started_at", Text, nullable=False),
    Column("record", Text, nullable=False), subject=True)
api_keys = owned_table("api_keys", Column("provider", String(40), primary_key=True),
    Column("wrapped_dek", Text, nullable=False), Column("ciphertext", Text, nullable=False),
    Column("last_four", String(4), nullable=False), Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False))
legacy_imports = owned_table("legacy_imports", Column("source_id", String(64), primary_key=True),
    Column("source_sha256", String(64), nullable=False), Column("record", Text, nullable=False))
schema_migrations = Table("schema_migrations", metadata,
    Column("version", Integer, primary_key=True), Column("applied_at", Text, nullable=False))

TENANT_TABLES = {name: table for name, table in metadata.tables.items() if "tenant_id" in table.c}
_transaction = ContextVar('tenant_transaction', default=None)


class UnscopedQuery(PermissionError):
    pass


def tenant_id(value):
    if type(value) is not int or value < 1:
        raise ValueError("A positive integer tenant_id is required")
    return value


def guard_statement(conn, statement, multiparams, params, options):
    if options.get('_schema_migration'):
        return statement,multiparams,params
    if any(isinstance(node, TextClause) for node in visitors.iterate(statement)):
        raise UnscopedQuery("Raw SQL is not permitted in the application query layer")
    touched = [node for node in visitors.iterate(statement)
               if isinstance(node, Table) and node.name in TENANT_TABLES]
    if touched and (not options.get("_tenant_scope_applied") or type(options.get("tenant_id")) is not int):
        raise UnscopedQuery("Tenant-owned queries require TenantTransaction and tenant_id")
    if touched:
        owner = tenant_id(options['tenant_id'])
        unique = set(touched)
        if isinstance(statement, Select):
            # The repository exposes single-table reads. Reject raw subqueries
            # and aliases rather than accidentally scoping the wrong FROM.
            if (len(unique) != 1 or sum(isinstance(n,Select) for n in visitors.iterate(statement)) != 1
                    or statement.get_final_froms() != [touched[0]]):
                raise UnscopedQuery('Use tenant-scoped repository reads instead of unscoped joins or subqueries')
            statement = statement.where(touched[0].c.tenant_id == owner)
        elif isinstance(statement, (Update,Delete)):
            statement = statement.where(statement.table.c.tenant_id == owner)
            if isinstance(statement,Update):
                for key in statement._values or {}:
                    if getattr(key,'name',key) == 'tenant_id':
                        raise UnscopedQuery('Tenant ownership cannot be changed')
        elif isinstance(statement, Insert):
            if statement.select is not None or statement._multi_values:
                raise UnscopedQuery('Use scoped insert_many for bulk tenant writes')
            supplied = [{getattr(k,'name',k):getattr(v,'value',v) for k,v in (statement._values or {}).items()}]
            supplied += list(multiparams or [])
            if params:supplied.append(params)
            for row in supplied:
                if row and row.get('tenant_id') != owner:
                    raise UnscopedQuery('Insert tenant_id must match the transaction owner')
        else:
            raise UnscopedQuery('Unsupported tenant-owned statement')
    return statement,multiparams,params


class Database:
    def __init__(self, url):
        options = {"hide_parameters": True}
        if str(url).startswith("sqlite"):
            options.update(poolclass=NullPool, connect_args={"timeout": 20})
        self.engine = create_engine(url, **options)
        if self.engine.dialect.name not in ("sqlite", "postgresql"):
            raise ValueError("Supported database backends are SQLite and PostgreSQL")
        if self.engine.dialect.name == "sqlite":
            @event.listens_for(self.engine, "connect")
            def configure_sqlite(connection, record):
                connection.isolation_level = None
                connection.execute("PRAGMA foreign_keys=ON")

            @event.listens_for(self.engine, "begin")
            def begin_sqlite(connection):
                # Serialize local writers, including email challenge issuance.
                connection.exec_driver_sql("BEGIN IMMEDIATE")
        with self.engine.begin() as connection:
            if self.engine.dialect.name=='postgresql':connection.execute(text('SELECT pg_advisory_xact_lock(847129103)'))
            metadata.create_all(connection)
        event.listen(self.engine, "before_execute", guard_statement, retval=True)
        @event.listens_for(self.engine, "before_cursor_execute")
        def reject_driver_sql(connection, cursor, statement, parameters, context, many):
            if context.compiled is None and statement != 'BEGIN IMMEDIATE' and not context.execution_options.get('_schema_migration'):
                raise UnscopedQuery('Driver SQL is not permitted in the application query layer')
        with self.engine.begin() as connection:
            statement = self.insert(schema_migrations).values(version=1, applied_at=now())
            connection.execute(statement.on_conflict_do_nothing(index_elements=["version"]))

    def migrate(self, version):
        with self.engine.begin() as connection:
            connection = connection.execution_options(_schema_migration=True)
            if self.engine.dialect.name=='postgresql':connection.execute(text('SELECT pg_advisory_xact_lock(847129103)'))
            metadata.create_all(connection)
            connection.execute(self.insert(schema_migrations).values(
                version=version,applied_at=now()).on_conflict_do_nothing(index_elements=['version']))

    @classmethod
    def local(cls, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        return cls("sqlite:///" + (directory / "tenant-store.sqlite3").resolve().as_posix())

    def insert(self, table):
        return (sqlite_insert if self.engine.dialect.name == "sqlite" else pg_insert)(table)

    def create_tenant(self, name, email=None, *, id=None, plan="free"):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Tenant name is required")
        values = dict(name=name.strip(), email=email, created_at=now(), plan=plan, status="active")
        if id is not None:
            values["id"] = tenant_id(id)
        with self.engine.begin() as connection:
            if id is not None:self._explicit_tenant_lock(connection)
            result = connection.execute(tenants.insert().values(**values))
            if id is not None:self._advance_tenant_sequence(connection)
            return int(result.inserted_primary_key[0])

    def _explicit_tenant_lock(self,connection):
        if self.engine.dialect.name=='postgresql':
            connection.execute(text('LOCK TABLE tenants IN SHARE ROW EXCLUSIVE MODE').execution_options(_schema_migration=True))

    def _advance_tenant_sequence(self,connection):
        if self.engine.dialect.name=='postgresql':
            connection.execute(text("SELECT setval(pg_get_serial_sequence('tenants','id'), GREATEST((SELECT MAX(id) FROM tenants),nextval(pg_get_serial_sequence('tenants','id'))),true)").execution_options(_schema_migration=True))

    def tenant(self, id):
        with self.engine.connect() as connection:
            row = connection.execute(select(tenants).where(tenants.c.id == tenant_id(id))).mappings().first()
            return dict(row) if row else None

    def ensure_operator(self):
        with self.engine.begin() as connection:
            self._explicit_tenant_lock(connection)
            connection.execute(self.insert(tenants).values(
                id=1, name="Local operator", email=None, created_at=now(), plan="free", status="active"
            ).on_conflict_do_nothing(index_elements=["id"]))
            self._advance_tenant_sequence(connection)

    @contextmanager
    def scoped(self, id):
        id = tenant_id(id)
        parent = _transaction.get()
        if parent is not None and parent.database is self:
            if parent.tenant_id != id:
                raise PermissionError('Cannot change tenant inside a transaction')
            yield parent
            return
        with self.engine.begin() as connection:
            owner = connection.execute(select(tenants.c.status).where(tenants.c.id == id).with_for_update()).scalar()
            if owner != "active":
                raise PermissionError("Tenant is unavailable")
            transaction = TenantTransaction(self, connection, id)
            token = _transaction.set(transaction)
            try:
                yield transaction
            finally:
                _transaction.reset(token)


class TenantTransaction:
    def __init__(self, database, connection, id):
        self.database, self.connection, self.tenant_id = database, connection, tenant_id(id)

    def _table(self, name):
        if name not in TENANT_TABLES:
            raise ValueError("Expected a tenant-owned table")
        return TENANT_TABLES[name]

    def _execute(self, statement, parameters=None):
        return self.connection.execute(statement.execution_options(
            tenant_id=self.tenant_id, _tenant_scope_applied=True), parameters or {})

    def select(self, name, columns=None, filters=None, *, order_by=(), limit=None, where=None):
        table = self._table(name)
        statement = select(*(table.c[key] for key in columns)) if columns else select(table)
        statement = statement.where(table.c.tenant_id == self.tenant_id)
        for key, value in (filters or {}).items():
            statement = statement.where(table.c[key] == value)
        if where is not None:
            statement = statement.where(where)
        for key in order_by:
            statement = statement.order_by(table.c[key.removeprefix("-")].desc() if key.startswith("-") else table.c[key])
        if limit is not None:
            statement = statement.limit(limit)
        return self._execute(statement)

    def _values(self, values):
        values = dict(values)
        if values.get("tenant_id", self.tenant_id) != self.tenant_id:
            raise PermissionError("Cannot write another tenant's rows")
        values["tenant_id"] = self.tenant_id
        return values

    def insert(self, name, values):
        return self._execute(self._table(name).insert().values(**self._values(values)))

    def insert_many(self, name, rows):
        if rows:
            return self._execute(self._table(name).insert(), [self._values(row) for row in rows])

    def upsert(self, name, values, *, update=None):
        table = self._table(name)
        values = self._values(values)
        statement = self.database.insert(table).values(**values)
        keys = [column.name for column in table.primary_key]
        changed = update if update is not None else [key for key in values if key not in keys]
        if any(key in keys for key in changed):
            raise PermissionError('Primary keys cannot be changed by an upsert')
        if changed:
            statement = statement.on_conflict_do_update(
                index_elements=keys, set_={key: getattr(statement.excluded, key) for key in changed},
                where=table.c.tenant_id == self.tenant_id)
        else:
            statement = statement.on_conflict_do_nothing(index_elements=keys)
        return self._execute(statement)

    def update(self, name, values, filters, *, where=None):
        table = self._table(name)
        if "tenant_id" in values:
            raise PermissionError("Tenant ownership cannot be changed")
        statement = table.update().values(**values).where(table.c.tenant_id == self.tenant_id)
        for key, value in filters.items():
            statement = statement.where(table.c[key] == value)
        if where is not None:
            statement = statement.where(where)
        return self._execute(statement)

    def delete(self, name, filters, *, where=None):
        table = self._table(name)
        statement = table.delete().where(table.c.tenant_id == self.tenant_id)
        for key, value in filters.items():
            statement = statement.where(table.c[key] == value)
        if where is not None:
            statement = statement.where(where)
        return self._execute(statement)

    def save_projection(self, run_id, result):
        graph = result.get("graph") or {}
        rows = {"evidence": result.get("evidence", []), "graph_nodes": graph.get("nodes", []),
                "graph_edges": graph.get("edges", []), "coverage": result.get("coverage_matrix", [])}
        for name, entries in rows.items():
            if not isinstance(entries, list):
                raise ValueError("Investigation projections must be lists")
            self.delete(name, {"investigation_id": run_id})
            self.insert_many(name, [dict(investigation_id=run_id, id=index, record=json.dumps(record))
                                    for index, record in enumerate(entries)])
