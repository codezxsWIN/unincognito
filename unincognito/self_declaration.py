"""Extract quoted self-declarations using platform names from the registry."""
from __future__ import annotations

from functools import lru_cache
import json
import re

from .platform_registry import identify_profile, platforms


SELF_REFERENCE = re.compile(
    r"\b(?:i\s+am|i['’]m|find\s+me|you\s+can\s+find\s+me|reach\s+me|"
    r"also\s+on|my\s+accounts|follow\s+me|i\s+write\s+at|i\s+post\s+on|"
    r"elsewhere|other\s+platforms)\b", re.IGNORECASE)
URL = re.compile(r'https?://[^\s<>\]\)]+', re.IGNORECASE)
AT_HANDLE = re.compile(r'(?<![\w@])@([\w.-]+)', re.UNICODE)
NEGATION = re.compile(r"\b(?:not|never|no\s+longer|isn['’]t|aren['’]t|don['’]t|doesn['’]t)\b", re.IGNORECASE)


@lru_cache(maxsize=1)
def _platform_names():
    names={}
    for platform in platforms():
        for label in (platform.name, platform.id):
            if label:
                names.setdefault(label.casefold(),set()).add(platform.id)
    expression='|'.join(re.escape(name) for name in sorted(names,key=len,reverse=True))
    return re.compile(r'(?<!\w)(?:'+expression+r')(?!\w)',re.IGNORECASE),names


def labelled_platform(quotation):
    """Recognize a complete first-person account label using registry names."""
    if not isinstance(quotation,str):return None
    match=re.fullmatch(r'\s*(?:[-*]\s*)?my\s+(.+?)\s*:\s*https?://\S+\s*',quotation,re.IGNORECASE)
    if not match:return None
    label=re.sub(r'\s+(?:profile|account|channel)$','',match[1].strip(),flags=re.IGNORECASE).casefold()
    matches=_platform_names()[1].get(label,set())
    return next(iter(matches)) if len(matches)==1 else None


def extract_self_declarations(text, source_url, source_hash, fetched_at):
    """Return one unverified, source-bound row per platform in each sentence."""
    if not isinstance(text,str) or not text or not all(isinstance(x,str) and x for x in (source_url,source_hash,fetched_at)):
        return []
    pattern,names=_platform_names()
    rows=[]
    # Single newlines can wrap a sentence; blank lines delimit paragraphs.
    for match in re.finditer(r'\S.*?(?:[.!?](?=\s|$)|(?=\n\s*\n)|$)',text,re.DOTALL):
        sentence=match.group().strip()
        if not sentence or not SELF_REFERENCE.search(sentence) or NEGATION.search(sentence):continue
        mentioned=[]
        for word in pattern.finditer(sentence):
            for platform in sorted(names[word.group().casefold()]):
                if platform not in mentioned:mentioned.append(platform)
        if not mentioned:continue
        urls=URL.findall(sentence)
        handles={}
        for url in urls:
            try:found=identify_profile(url.rstrip('.,;:!?'))
            except (TypeError,ValueError):continue
            if found and found[0].id in mentioned:
                handles.setdefault(found[0].id,found[1])
        plain=URL.sub('',sentence)
        mentions=AT_HANDLE.findall(plain)
        if len(mentioned)==1 and len(set(mentions))==1:
            for platform in mentioned:handles.setdefault(platform,mentions[0])
        for platform in mentioned:
            rows.append(dict(type='self_declaration',quote=sentence,declared_platform=platform,
                             declared_handle=handles.get(platform),source_url=source_url,
                             source_hash=source_hash,fetched_at=fetched_at))
    return rows


def annotate_profile(page):
    """Attach declarations to a fetched focal profile or its profile README."""
    if page.response.state!='ok' or not page.raw.get('context_is_biographical',True):
        return page
    text=page.text
    if not isinstance(text,str) or not text:return page
    texts=[text]
    try:decoded=json.loads(text)
    except (ValueError,TypeError):decoded=None
    if isinstance(decoded,dict):
        texts=[decoded[key] for key in ('bio','description','about','summary','note')
               if isinstance(decoded.get(key),str)]
    existing={json.dumps(f,sort_keys=True,ensure_ascii=False) for f in page.facts}
    for value in texts:
        for row in extract_self_declarations(value,page.response.url,page.response.body_hash,page.response.fetched_at):
            record=dict(row,field='self_declaration')
            key=json.dumps(record,sort_keys=True,ensure_ascii=False)
            if key not in existing:page.facts.append(record);existing.add(key)
    return page
