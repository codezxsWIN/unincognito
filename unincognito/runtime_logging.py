"""Allowlisted operational logs: no request paths, query strings or payloads."""
import json
import logging
import logging.config
from datetime import datetime,timezone


class SafeJSON(logging.Formatter):
    def format(self,record):
        result={'timestamp':datetime.now(timezone.utc).isoformat(),'level':record.levelname,'logger':record.name}
        if record.name=='unincognito.http' and isinstance(record.msg,dict):
            result.update({key:record.msg[key] for key in ('event','method','route','status','duration_ms') if key in record.msg})
        elif record.name in {'unincognito.scan_jobs','unincognito.tenant_erasure'} and isinstance(record.msg,dict):
            result.update({key:record.msg[key] for key in ('event','error_type') if key in record.msg})
        else:
            result['event']='runtime_event'
            if record.exc_info:result['error_type']=record.exc_info[0].__name__
        # Third-party messages and traceback text may contain URLs, SQL or keys.
        return json.dumps(result,separators=(',',':'))


def configure_logging():
    logging.config.dictConfig({'version':1,'disable_existing_loggers':False,
        'formatters':{'safe':{'()':SafeJSON}},'handlers':{'safe':{'class':'logging.StreamHandler','formatter':'safe','stream':'ext://sys.stderr'}},
        'root':{'handlers':['safe'],'level':'INFO'},
        'loggers':{name:{'handlers':[],'propagate':True} for name in ('uvicorn','uvicorn.error','uvicorn.access')}})
