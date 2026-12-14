"""Shared saved-run table projections and spreadsheet-safe CSV downloads."""
import csv
import io
import json

COLUMNS={
    'evidence':['type','quote','source_url','confidence','fetched_at'],
    'email_evidence':['method','type','quote','source_url','fetched_at'],
    'identities':['handle','platform_if_known','evidence_quote','source_url'],
    'coverage':['handle','platform','result','http_status','reason','source_url'],
    'activity':['url','status','state','note','fetched_at']}


def evidence_rows(result):
    rows=[*((result.get('graph') or {}).get('evidence') or []),*(result.get('email_discovery_evidence') or []),*(result.get('evidence') or [])]
    seen=set();unique=[]
    for row in rows:
        key=json.dumps(row,sort_keys=True,ensure_ascii=False)
        if key not in seen:unique.append(row);seen.add(key)
    return unique


def table_rows(result,name,query=''):
    if name not in COLUMNS:raise ValueError('Unsupported findings table')
    if not isinstance(query,str) or len(query)>200:raise ValueError('Findings filter must contain at most 200 characters')
    rows={'evidence':lambda:evidence_rows(result),'email_evidence':lambda:result.get('email_discovery_evidence') or [],
          'identities':lambda:result.get('discovered_identities') or [],'coverage':lambda:result.get('coverage_matrix') or [],
          'activity':lambda:result.get('events') or []}[name]()
    query=query.strip().casefold()
    return [row for row in rows if query in json.dumps(row,ensure_ascii=False).casefold()]


def cell(row,key):
    if key=='source_url':return row.get('source_url') or row.get('page_url') or row.get('url')
    if key=='quote':return row.get('quote') or row.get('evidence_quote') or row.get('evidence')
    if key=='result':return row.get('result') or row.get('state') or row.get('classification')
    if key=='http_status':return row.get('http_status',row.get('status'))
    return row.get(key)


def csv_download(result,name,query=''):
    rows=table_rows(result,name,query);stream=io.StringIO(newline='');writer=csv.writer(stream)
    writer.writerow(COLUMNS[name])
    def safe(value):
        text='' if value is None else json.dumps(value,ensure_ascii=False) if isinstance(value,(list,dict)) else str(value)
        # Public page content is untrusted spreadsheet input, including leading whitespace.
        return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text
    for row in rows:writer.writerow([safe(cell(row,key)) for key in COLUMNS[name]])
    return stream.getvalue().encode('utf-8-sig')
