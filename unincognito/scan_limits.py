"""Named, persisted limits shared by CLI, HTTP, engine and transport."""
PROFILES={'quick':{'requests':200,'seconds':240,'waves':3},
          'deep':{'requests':1000,'seconds':1200,'waves':3}}


def scan_limits(profile=None,*,identifier=False,budget=None):
    name=profile or ('deep' if identifier else 'quick')
    if name not in PROFILES:raise ValueError('Scan profile must be quick or deep')
    limits=dict(PROFILES[name],profile=name)
    if budget is not None:
        if type(budget) is not int or not 1<=budget<=10000:raise ValueError('Request budget must be between 1 and 10000')
        limits['requests']=budget
    return limits
