"""Background execution of claimed, fenced tenant scan jobs."""
import threading
import logging
from sqlalchemy import select
from .quota import LeaseLost
from . import audit
from .tenant_db import tenants


class ScanWorkers:
    def __init__(self,quotas,factory):
        self.quotas,self.factory=quotas,factory
        self.stop_event=threading.Event();self.active={};self.thread=None;self.lock=threading.Lock()
        self.poll_lock=threading.Lock();self.cursor=0;self.last_error=None

    def run_claimed(self,tenant_id,job):
        with audit.using(job.get('audit')):
            return self._run_claimed(tenant_id,job)

    def _run_claimed(self,tenant_id,job):
        ended=threading.Event()
        def heartbeat():
            while not ended.wait(self.quotas.limits.lease_seconds/3):
                try:self.quotas.heartbeat(tenant_id,job['id'],job['token'])
                except (PermissionError,LeaseLost):return
                except Exception as exc:self.last_error=type(exc).__name__
        pulse=threading.Thread(target=heartbeat,daemon=True);pulse.start()
        engine=None
        try:
            if self.stop_event.is_set():raise LeaseLost()
            def persist(result):
                if self.stop_event.is_set():raise LeaseLost()
                self.quotas.save_snapshot(tenant_id,job['id'],job['token'],result)
            engine=self.factory.create(tenant_id,job['operator_id'],job['subject_id'],mode='live',
                job_id=job['id'],job_token=job['token'],progress=persist,**job['options'])
            callback=engine.net.before_request
            def dispatch(method,url):
                if self.stop_event.is_set():raise LeaseLost()
                return callback(method,url)
            engine.net.before_request=dispatch
            persist(engine.result())
            result=engine.run()
            self.quotas.finish(tenant_id,job['id'],job['token'],result,
                error_code='request_quota_exhausted' if 'quota exhausted' in engine.net.exhaustion_reason() else None)
        except (LeaseLost,PermissionError):
            # A stale worker cannot mutate a scan after another process has
            # expired its lease or the tenant/consent has been revoked.
            try:
                self.quotas.interrupt(tenant_id,job['id'],job['token'])
            except (LeaseLost,PermissionError):pass
            except Exception as failure:self.last_error=type(failure).__name__
        except Exception as exc:
            # Never persist exception strings: provider diagnostics can contain
            # credentials or private request data.
            try:
                saved=self.quotas.store(tenant_id).run(job['id']) or {}
                saved.update(state='error',warning='Scan failed; saved observations are retained.',error_type=type(exc).__name__)
                self.quotas.finish(tenant_id,job['id'],job['token'],saved,state='error',error_code=type(exc).__name__)
            except (LeaseLost,PermissionError):pass
            except Exception as failure:self.last_error=type(failure).__name__
        finally:
            ended.set();pulse.join(timeout=1)

    def tick(self):
        if not self.poll_lock.acquire(blocking=False):return
        try:self._tick()
        finally:self.poll_lock.release()

    def _tick(self):
        with self.lock:
            self.active={key:thread for key,thread in self.active.items() if thread.is_alive()}
            room=self.quotas.limits.workers-len(self.active)
        if room<=0:return
        with self.quotas.database.engine.connect() as connection:
            ids=connection.execute(select(tenants.c.id).where(tenants.c.status=='active').order_by(tenants.c.id)).scalars().all()
        if not ids:return
        offset=self.cursor%len(ids);ids=ids[offset:]+ids[:offset];self.cursor+=1
        while room>0:
            claimed=False
            for tenant_id in ids:
                if self.stop_event.is_set() or room<=0:return
                job=self.quotas.claim(tenant_id)
                if not job:continue
                claimed=True
                thread=threading.Thread(target=self.run_claimed,args=(tenant_id,job),daemon=True)
                with self.lock:self.active[(tenant_id,job['id'])]=thread
                thread.start();room-=1
            if not claimed:return

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stop_event.clear()
        def loop():
            while not self.stop_event.is_set():
                try:self.tick();self.last_error=None
                except Exception as exc:
                    self.last_error=type(exc).__name__
                    logging.getLogger(__name__).error({'event':'scan_worker_poll_failed','error_type':type(exc).__name__})
                self.stop_event.wait(.5)
        self.thread=threading.Thread(target=loop,daemon=True);self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=2)
        with self.lock:threads=list(self.active.values())
        for thread in threads:thread.join(timeout=.2)
