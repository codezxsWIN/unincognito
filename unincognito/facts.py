"""Sourced public profile attributes; these do not independently score identity."""
import json


def public_facts(response, values):
    return [dict(field=field, value=value, source_url=response.url, source_hash=response.body_hash,
                 fetched_at=response.fetched_at, quote=json.dumps({field:value},ensure_ascii=False),
                 quote_format='parsed provider fields', identity_probability=None)
            for field,value in values.items() if value is not None and isinstance(value,(str,int,float,bool))
            and (not isinstance(value,str) or 0 < len(value) <= 10000)]
