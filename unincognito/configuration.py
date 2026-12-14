"""Local search settings; credentials never enter request URLs or receipts."""
import os
from pathlib import Path


SEARCH_PROVIDERS = {
    "brave": ("BRAVE_SEARCH_API_KEY", "api.search.brave.com"),
    "groq": ("GROQ_API_KEY", "api.groq.com"),
    "tavily": ("TAVILY_API_KEY", "api.tavily.com"),
}
LOCAL_SETTINGS = {"UNINCOGNITO_SEARCH_PROVIDER", "GROQ_SEARCH_MODEL", "HIBP_API_KEY", "UNINCOGNITO_MIN_RELEVANCE",
                  'SESSION_SIGNING_KEY','MASTER_ENCRYPTION_KEY','NEW_MASTER_ENCRYPTION_KEY','APP_ORIGIN','APP_ENV','DATABASE_URL',
                  *(entry[0] for entry in SEARCH_PROVIDERS.values())}


LOCAL_SETTINGS.update({'UNINCOGNITO_'+tier+'_'+kind for tier in ('FREE','PRO') for kind in ('SCANS','CONCURRENT','REQUESTS')})
LOCAL_SETTINGS.update({'UNINCOGNITO_API_PER_MINUTE','UNINCOGNITO_AUTH_PER_MINUTE','UNINCOGNITO_LEASE_SECONDS','UNINCOGNITO_WORKERS'})
LOCAL_SETTINGS.update({'BILLING_DISABLED','STRIPE_SECRET_KEY','STRIPE_WEBHOOK_SECRET','STRIPE_PRO_PRICE_ID','STRIPE_PAYMENT_GRACE_DAYS'})
LOCAL_SETTINGS.add('ERASURE_GRACE_DAYS')
LOCAL_SETTINGS.update({'UNINCOGNITO_SMTP_'+name for name in ('HOST','FROM','PORT','TLS','USERNAME','PASSWORD')})


def default_search_provider():
    return os.getenv("UNINCOGNITO_SEARCH_PROVIDER") or (
        "tavily" if os.getenv("TAVILY_API_KEY") else
        "groq" if os.getenv("GROQ_API_KEY") else "brave")


def load_local_env(path=None):
    """Read literal settings from .env in the launch directory, without executing it.

    Existing process environment values take precedence. Unknown settings are
    ignored; neither values nor source lines are included in error messages.
    """
    path = Path(path) if path is not None else Path.cwd() / ".env"
    if not path.exists():
        return
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, separator, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not separator:
            raise ValueError(f"Invalid .env entry on line {line_number}; use NAME=value")
        if name not in LOCAL_SETTINGS:
            continue
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError(f"Unclosed .env value on line {line_number}")
            value = value[1:-1]
        if value:
            os.environ.setdefault(name, value)
