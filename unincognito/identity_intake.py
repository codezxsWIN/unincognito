"""Explicit email/username search inputs; these do not verify mailbox ownership."""
import re
import json


def parse_subject_context(value):
    """Accept a context JSON object or the documented 'name, city' shorthand."""
    if not value:return {}
    if value.lstrip().startswith('{'):
        result=json.loads(value)
        if not isinstance(result,dict) or any(not isinstance(item,str) for item in result.values()):
            raise ValueError('Context must be an object with text values')
        return result
    parts=[item.strip() for item in value.split(',')]
    if len(parts)!=2 or not all(parts):raise ValueError('Context must be JSON or "name, city"')
    return {'name':parts[0],'city':parts[1]}


def identifier_seed(context):
    email=context.get('seed_email','')
    username=context.get('seed_username','')
    if not isinstance(email,str) or not isinstance(username,str):
        raise ValueError('Email and username seeds must be text')
    if email and username:raise ValueError('Provide one email or username seed')
    if email:
        if not re.fullmatch(r'[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?\.[A-Za-z]{2,63}',email):
            raise ValueError('Provide a valid email address')
        return email.split('@',1)[0],email
    if username:
        if not re.fullmatch(r'[\w.\-]{1,100}',username,flags=re.UNICODE):
            raise ValueError('Username may contain letters, numbers, dots, underscores and dashes')
        return username,''
    return None
