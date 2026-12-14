"""Public-source parsing for verified mailbox audits; no login attempts."""
from __future__ import annotations
from email.utils import parseaddr
from datetime import datetime
from html.parser import HTMLParser
import hashlib
import json
import re
from urllib.parse import unquote,urlsplit,parse_qs
from .email_verification import normalize_email
from .net import Transport

EMAIL_RE=re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}")


def same_mailbox(candidate,address):
    try:return normalize_email(candidate)==normalize_email(address)
    except ValueError:return False


def card_mailbox(value):
    if not isinstance(value,str):return value
    return unquote(value[7:].split('?',1)[0]) if value[:7].lower()=='mailto:' else value


def hkp_uids(body,address,timestamp):
    """Parse the documented machine-readable HKP index, not HTML/key armor."""
    lines=[line for line in body.splitlines() if line.strip()]
    if not lines:raise ValueError('Empty HKP index')
    keys=[];current=None;expected=None
    for line in lines:
        fields=line.split(':');kind=fields[0]
        if kind=='info':
            if expected is not None or len(fields)!=3 or fields[1]!='1' or not fields[2].isdigit():raise ValueError('Invalid HKP info record')
            expected=int(fields[2]);continue
        if kind=='pub':
            if len(fields)<2 or not re.fullmatch(r'(?:[A-Fa-f0-9]{8}|[A-Fa-f0-9]{16}|[A-Fa-f0-9]{40}|[A-Fa-f0-9]{64})',fields[1]):raise ValueError('Invalid HKP key identifier')
            fields+=['']*max(0,7-len(fields))
            current={'key_id':fields[1].upper(),'flags':fields[6],'expiration':fields[5],'uids':[]};keys.append(current)
        elif kind=='uid':
            if current is None or len(fields)<2:raise ValueError('HKP UID without a primary key')
            fields+=['']*max(0,5-len(fields))
            if re.search(r'%(?![0-9A-Fa-f]{2})',fields[1]):raise ValueError('Invalid HKP percent escape')
            try:uid=unquote(fields[1],encoding='utf-8',errors='strict')
            except UnicodeError:raise ValueError('Invalid HKP UID encoding') from None
            if not uid or len(uid)>10000:raise ValueError('Invalid HKP UID length')
            emails=sorted(set(EMAIL_RE.findall(uid)))
            current['uids'].append(dict(uid=uid,emails=emails,flags=fields[4],expiration=fields[3],raw_record=line))
        else:raise ValueError('Unexpected record in HKP index')
    if expected is not None and expected!=len(keys):raise ValueError('HKP key count did not match returned records')
    if not keys and expected!=0:raise ValueError('HKP response did not contain an index')
    def restricted(flags,expiration):
        if set(flags)&set('rde'):return True
        if expiration:
            if not expiration.isdigit():raise ValueError('Invalid HKP expiration')
            return 0<int(expiration)<=timestamp
        return False
    rows=[]
    for key in keys:
        for record in key['uids']:
            if not any(same_mailbox(value,address) for value in record['emails']):continue
            name,_=parseaddr(record['uid'])
            inactive=restricted(key['flags'],key['expiration']) or restricted(record['flags'],record['expiration'])
            rows.append(dict(site='keys.openpgp.org',evidence_class='public mention',quote=record['raw_record'],
                uid=record['uid'],real_name=name,key_id=key['key_id'],related_emails=record['emails'],
                key_status='revoked_disabled_or_expired' if inactive else 'not_flagged_by_server',
                interpretation='Keyserver-published UID. Signatures and real-world identity are not independently verified; other UID emails are displayed, never queried.',
                confidence='Exact verified-mailbox string in a published UID; not a cryptographic ownership proof'))
    return rows


def keyserver_observations(response,address):
    """Interpret this exact public HKP lookup, never account registration."""
    try:
        parsed=urlsplit(response.resolved_url or response.url.split('#',1)[0])
        query=parse_qs(parsed.query)
        search=query.get('search',[])
        bound=(parsed.scheme=='https' and parsed.hostname=='keys.openpgp.org' and parsed.port in (None,443)
            and not parsed.username and not parsed.password and parsed.path=='/pks/lookup'
            and query.get('op')==['index'] and query.get('options')==['mr']
            and len(search)==1 and same_mailbox(search[0],address))
    except ValueError:bound=False
    if not bound:return dict(state='unknown',rows=[],note='Keyserver response does not bind to this exact mailbox index lookup')
    if response.state!='ok':
        prefix='No key found for email address '
        message=response.body.strip()
        if response.state=='absent' and response.status==404 and message.startswith(prefix) and same_mailbox(message[len(prefix):],address):
            return dict(state='no_match',rows=[],note='No published key returned by this keyserver for the exact mailbox at the recorded time; other keyservers and undisclosed identities were not searched. No account-registration or mailbox-ownership conclusion.')
        return dict(state='unknown' if response.state=='absent' else response.state,rows=[],note=response.note or 'Keyserver request did not yield a usable index; no account-absence conclusion')
    try:rows=hkp_uids(response.body,address,datetime.fromisoformat(response.fetched_at).timestamp())
    except (ValueError,TypeError):return dict(state='malformed',rows=[],note='Invalid machine-readable keyserver index')
    state='ok' if rows else 'unknown' if any(line.startswith('pub:') for line in response.body.splitlines()) else 'no_match'
    return dict(state=state,rows=rows,note='Published UIDs only. Server flags are retained; signatures and real-world identity are not independently verified. No current-registration conclusion.')


class VisibleMailbox(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.skip=0;self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript'):self.skip+=1
        if not self.skip and tag=='a':
            href=dict(attrs).get('href')
            if isinstance(href,str) and href.lower().startswith('mailto:'):
                self.parts.append(unquote(href.split('?',1)[0]))
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript'):self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip:self.parts.append(data)


def mailbox_quote(body,content_type,address):
    if not isinstance(body,str) or not isinstance(content_type,str):return ''
    if 'html' in content_type.lower():
        parser=VisibleMailbox();parser.feed(body);text=' '.join(parser.parts)
    elif any(value in content_type.lower() for value in ('text/plain','message/rfc822','application/mbox')):text=body
    else:return ''
    for match in EMAIL_RE.finditer(text):
        if same_mailbox(match.group(),address):return text[max(0,match.start()-120):min(len(text),match.end()+120)].strip()
    return ''


def normalize_domain(value):
    if not isinstance(value,str):raise ValueError('Domain must be text')
    value=value.strip().lower().rstrip('.')
    if len(value)>253 or not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}',value):raise ValueError('Supply a DNS domain, not a URL, email or IP address')
    if any(not label or len(label)>63 or label.startswith('-') or label.endswith('-') for label in value.split('.')):raise ValueError('Invalid domain label')
    return value


def rdap_projection(data,address,domain):
    email_hash=hashlib.sha256(address.encode()).hexdigest()
    allowed_roles={'registrant','administrative','technical','abuse','billing','registrar','reseller','sponsor','proxy','notifications','noc'}
    if isinstance(data,dict) and data.get('projection_type')=='rdap-email-match':
        if data.get('email_sha256')!=email_hash or data.get('domain')!=domain:raise ValueError('RDAP projection binding mismatch')
        matches=data.get('matches')
        if not isinstance(matches,list):raise ValueError('Invalid saved RDAP projection')
        safe=[]
        for match in matches:
            if not isinstance(match,dict) or not isinstance(match.get('email'),str) or not same_mailbox(card_mailbox(match['email']),address):raise ValueError('Invalid saved RDAP match')
            roles=match.get('roles',[])
            safe.append({'email':match['email'],'roles':[role for role in roles if role in allowed_roles] if isinstance(roles,list) else []})
        return dict(projection_type='rdap-email-match',email_sha256=email_hash,domain=domain,matches=safe,
            truncated=data.get('truncated') is True,coverage='Only matching email fields retained. Other contact data discarded.')
    if not isinstance(data,dict) or str(data.get('ldhName','')).casefold()!=domain:raise ValueError('RDAP response did not bind the requested domain')
    matches=[];pending=list(data.get('entities',[])) if isinstance(data.get('entities'),list) else []
    seen=0
    while pending and seen<200:
        entity=pending.pop(0);seen+=1
        if not isinstance(entity,dict):continue
        children=entity.get('entities',[])
        if isinstance(children,list):pending.extend(children[:200])
        card=entity.get('vcardArray')
        if not isinstance(card,list) or len(card)!=2 or not isinstance(card[1],list):continue
        roles=entity.get('roles',[]);roles=[v for v in roles if isinstance(v,str) and v in allowed_roles] if isinstance(roles,list) else []
        for field in card[1]:
            if not isinstance(field,list) or len(field)<4 or field[0]!='email':continue
            for value in field[3] if isinstance(field[3],list) else [field[3]]:
                if isinstance(value,str) and same_mailbox(card_mailbox(value),address):
                    record={'email':value,'roles':roles}
                    if record not in matches:matches.append(record)
    return dict(projection_type='rdap-email-match',email_sha256=email_hash,domain=domain,matches=matches,
        truncated=bool(pending),coverage='Only matching email fields retained. Other contact names, addresses, phones and emails discarded.')


class RdapEmailTransport(Transport):
    """Persist only address-bound projections, including across RDAP redirects."""
    def __init__(self,*args,address,domain,**kwargs):
        self.address,self.domain=address,domain
        super().__init__(*args,**kwargs)

    def put(self,response):
        if response.state=='ok':
            try:
                projected=rdap_projection(json.loads(response.body),self.address,self.domain)
                response.body=json.dumps(projected,sort_keys=True);response.projection_type='rdap-email-match'
                response.note='Privacy-filtered RDAP email projection; full contact records were not saved'
            except (ValueError,TypeError,KeyError):
                response.body='';response.state='malformed';response.note='RDAP response could not be safely projected'
        else:
            response.body=''
        super().put(response)

    def cached(self,url):
        response=super().cached(url)
        if response and response.state=='ok':
            if response.projection_type!='rdap-email-match':return None
            try:rdap_projection(json.loads(response.body),self.address,self.domain)
            except (ValueError,TypeError,KeyError):return None
        return response


def public_url(value,host=None):
    if not isinstance(value,str):return ''
    try:
        parsed=urlsplit(value)
        if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None,80,443):return ''
        if host and parsed.hostname!=host:return ''
    except ValueError:return ''
    return value


def gravatar_observations(response,expected_sha256):
    """Parse public-profile visibility, not private registration or mailbox ownership."""
    if not isinstance(expected_sha256,str) or not re.fullmatch(r'[a-f0-9]{64}',expected_sha256):
        raise ValueError('Expected a normalized SHA-256 email identifier')
    endpoint='https://api.gravatar.com/v3/profiles/'+expected_sha256
    if response.url!=endpoint or response.resolved_url not in ('',endpoint):
        return dict(state='unknown',rows=[],note='Gravatar response URL did not bind to the expected profile-hash endpoint')
    if response.status in (404,410):
        try:error=json.loads(response.body)
        except (ValueError,TypeError):error=None
        if response.status==404 and isinstance(error,dict) and error.get('error')=='Profile not found':
            return dict(state='no_match',rows=[],note='No public Gravatar profile returned for this hash; hidden profiles and current account registration are not determined')
        return dict(state='unknown',rows=[],note='Public Gravatar profile unavailable; this does not establish account absence')
    if response.state!='ok':return dict(state=response.state,rows=[],note=response.note)
    try:data=json.loads(response.body)
    except (ValueError,TypeError):return dict(state='malformed',rows=[],note='Gravatar profile response is not valid JSON')
    if not isinstance(data,dict) or not isinstance(data.get('hash'),str) or data['hash'].lower()!=expected_sha256 or not public_url(data.get('profile_url'),host='gravatar.com'):
        return dict(state='malformed',rows=[],note='Gravatar profile did not bind to the expected email hash')
    if any(data.get(key) is not None and not isinstance(data[key],str) for key in ('display_name','description','avatar_url')):
        return dict(state='malformed',rows=[],note='Gravatar public profile text fields have invalid types')
    rows=[dict(site='Gravatar',profile_url=data['profile_url'],evidence_class='public profile',
        quote=json.dumps({key:data.get(key,'') for key in ('hash','display_name','profile_url','description','avatar_url')},ensure_ascii=False),
        interpretation='Public profile returned for the queried primary-email hash; this lookup does not verify mailbox control.',
        confidence='Exact SHA-256 response binding; not a calibrated identity probability')]
    accounts=data.get('verified_accounts',[])
    if not isinstance(accounts,list):return dict(state='malformed',rows=[],note='Malformed linked-account list')
    seen={data['profile_url']}
    for account in accounts:
        if not isinstance(account,dict) or account.get('is_hidden') is not False:continue
        url=public_url(account.get('url'))
        if not url or url in seen:continue
        seen.add(url);label=account.get('service_label')
        rows.append(dict(site=label if isinstance(label,str) and label.strip() else urlsplit(url).hostname,
            profile_url=url,evidence_class='published cross-link',quote=json.dumps(account,ensure_ascii=False),
            interpretation='Gravatar publishes this linked account; destination has not been fetched or independently confirmed.',
            confidence='One source family: Gravatar. Multiple fields do not add independent support.'))
    return dict(state='ok',rows=rows,note='Public-profile hash binding; linked destinations and current registrations remain unconfirmed')


def commit_observations(data,address,role="author"):
    if role not in ("author","committer"):raise ValueError("Unknown commit email role")
    if not isinstance(data,dict) or not isinstance(data.get('items'),list) or type(data.get('total_count')) is not int or type(data.get('incomplete_results')) is not bool:
        raise ValueError('Commit search response has no valid result/coverage fields')
    if data['total_count']<len(data['items']) or data['total_count']<0:raise ValueError('Inconsistent commit search count')
    rows=[];seen=set()
    for item in data['items']:
        if not isinstance(item,dict) or not isinstance(item.get('commit'),dict):continue
        author=item['commit'].get(role)
        if not isinstance(author,dict) or not same_mailbox(author.get('email'),address):continue
        url=public_url(item.get('html_url'),host='github.com')
        if not url or not re.fullmatch(r'/[^/]+/[^/]+/commit/[a-fA-F0-9]{40,64}',urlsplit(url).path) or url in seen:continue
        seen.add(url);account=item.get(role);repository=item.get('repository')
        account=account if isinstance(account,dict) else {};repository=repository if isinstance(repository,dict) else {}
        profile=public_url(account.get('html_url'),host='github.com')
        login=account.get('login')
        if not isinstance(login,str) or not re.fullmatch(r'[A-Za-z0-9-]{1,39}',login) or urlsplit(profile).path.strip('/').casefold()!=login.casefold():profile=''
        fields=dict(commit_url=url,commit_identity={key:author[key] for key in ('name','email','date') if key in author},role=role,
            account={key:account[key] for key in ('login','html_url') if key in account},repository={key:repository[key] for key in ('full_name','html_url') if key in repository})
        fields['commit_'+role]=fields.pop('commit_identity')
        rows.append(dict(site='GitHub',evidence_class='public commit',profile_url=profile,commit_url=url,
            role=role,repository_url=public_url(repository.get('html_url'),host='github.com'),quote=json.dumps(fields,ensure_ascii=False),
            interpretation='Exact email in public author metadata. Author fields can be self-reported or spoofed; this does not prove ownership of the attributed account.',
            confidence='Literal email match in parsed commit metadata; not an identity probability'))
    partial=data['incomplete_results'] or data['total_count']>len(data['items'])
    state='partial' if partial else 'ok' if rows else 'no_match' if data['total_count']==0 else 'unknown'
    return dict(rows=rows,state=state)
