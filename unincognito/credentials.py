"""Immutable per-run credentials; never a serializable evidence object."""
from collections.abc import Mapping
from types import MappingProxyType

NAMES=('TAVILY_API_KEY','HIBP_API_KEY','GROQ_API_KEY','BRAVE_SEARCH_API_KEY',
       'GITHUB_TOKEN','GRAVATAR_API_KEY','VIMEO_ACCESS_TOKEN','TWITCH_ACCESS_TOKEN',
       'TWITCH_CLIENT_ID','DISCORD_OAUTH_TOKEN','XBOX_AUTHORIZATION','X_BEARER_TOKEN')


class SecretValues(Mapping):
    def __init__(self,values):
        if not isinstance(values,Mapping) or any(k not in NAMES or not isinstance(v,str)
                or any(ch in v for ch in '\r\n') for k,v in values.items()):
            raise ValueError('Invalid provider credential mapping')
        self._values=MappingProxyType(dict(values))
    def __getitem__(self,key):return self._values[key]
    def __iter__(self):return iter(self._values)
    def __len__(self):return len(self._values)
    def __repr__(self):return '<redacted provider credentials>'
    __str__=__repr__
