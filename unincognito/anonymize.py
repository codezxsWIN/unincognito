"""Consistent per-run redaction of exported identities and log records."""
import re
import unicodedata
from urllib.parse import unquote_plus, urlsplit

from .email_public import EMAIL_RE
from .platform_registry import identify_profile


class Anonymizer:
    def __init__(self, subject_name=""):
        self.subject_name = subject_name
        self.handles = {}
        self.spellings = {}

    def _handle(self, value):
        if isinstance(value,str) and 1<=len(value)<=100 and all(self._handle_character(ch) for ch in value):
            key=value.casefold()
            if key not in self.handles:self.handles[key]=f"[handle-{len(self.handles)+1}]"
            self.spellings.setdefault(key,set()).add(value)

    @staticmethod
    def _handle_character(value):
        return value.isalnum() or value in '._-' or unicodedata.category(value).startswith('M')

    def learn(self, value):
        if isinstance(value, dict):
            handle = value.get("handle")
            host = urlsplit(value.get("url") or value.get("profile_url") or "").hostname
            if handle and handle != host:
                self._handle(handle)
            for handle in value.get("extracted_handles", []):
                self._handle(handle)
            for item in value.values():
                self.learn(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                self.learn(item)
        elif isinstance(value, str):
            match = identify_profile(value) if value.startswith(("https://", "http://")) else None
            if match:
                self._handle(match[1])

    def redact(self, value):
        self.learn(value)
        if isinstance(value, str):
            text = unquote_plus(value) if re.search(r"%[0-9a-fA-F]{2}", value) else value
            text = EMAIL_RE.sub("[redacted]", text)
            text = re.sub(r"email-sha256:[a-f0-9]{64}", "[redacted]", text, flags=re.I)
            if self.subject_name and "://" not in self.subject_name:
                text = re.sub(re.escape(self.subject_name), "[subject]", text, flags=re.I)
            # Longer handles go first so aliases that contain a shorter handle
            # retain their own stable label.
            for handle in sorted(self.handles, key=len, reverse=True):
                hosts = [match.span() for match in re.finditer(r"https?://[^/\s?#]+", text)]
                def replacement(match):
                    if any(start <= match.start() < end for start, end in hosts):
                        return match[0]
                    if match.start() and self._handle_character(text[match.start()-1]):return match[0]
                    suffix=text[match.end():]
                    if suffix and self._handle_character(suffix[0]):
                        # A sentence-ending period/ellipsis is punctuation; a
                        # dotted extension followed by another name is not.
                        tail=suffix.lstrip('.')
                        punctuation=suffix.startswith('.') and (not tail or not self._handle_character(tail[0]))
                        if not punctuation:return match[0]
                    return self.handles[handle]
                spellings={handle,*self.spellings.get(handle,())}
                pattern='|'.join(re.escape(value) for value in sorted(spellings,key=len,reverse=True))
                text = re.sub(pattern,replacement,text,flags=re.I)
            return text
        if isinstance(value, dict):
            output={self.redact(key): self.redact(item) for key, item in value.items()}
            if any(isinstance(value.get(key),str) and output.get(key)!=value[key] for key in ('quote','evidence_quote')):
                output['quote_redacted']=True
            return output
        if isinstance(value, (list, tuple)):
            return [self.redact(item) for item in value]
        return value

    def result(self, result):
        output = self.redact(result)
        output["subject_name"] = "[subject]"
        output["anonymized"] = True
        seed_url = output.get("graph", {}).get("seed_url")
        for node in output.get("graph", {}).get("nodes", []):
            if node.get("url") == seed_url:
                node["name"] = node["label"] = "[subject]"
        return output
