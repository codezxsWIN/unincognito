"""Isolated, explicitly synthetic offline workspace for the review browser test."""
import base64
import sys

from unincognito.engine import Engine
from unincognito.server import serve
from test_account_review_expansion import prepare, put


root, store, previous, seed, selected, wrong = prepare(sys.argv[1])
previous['synthetic'] = True
for node in previous['graph']['nodes']:
    node.update(platform='GitHub', handle=node['url'].rsplit('/', 1)[-1],
                name=node['url'].rsplit('/', 1)[-1], state='unverified_lead', tier='possible',
                score=.2, explanation='Synthetic UI test lead')
store.save_run('original', 'adult', previous)
engine = Engine(store, 'adult', root/'cache', 'offline')
put(engine, 'https://api.github.com/users/approved-alias', dict(login='approved-alias',
    type='User', name='Example Adult', bio='Student. public@example.org', blog='https://example.org/about'))
put(engine, 'https://api.github.com/users/approved-alias/social_accounts', [])
text = 'My blog: https://medium.com/@another-alias\n'
put(engine, 'https://api.github.com/repos/approved-alias/approved-alias/readme',
    dict(encoding='base64', content=base64.b64encode(text.encode()).decode()))
put(engine, 'https://api.github.com/users/approved-alias/repos?type=owner&sort=updated&direction=desc&per_page=30', [])
put(engine, 'https://example.org/about', '<main><p>Phone: +1 202 555 0147</p>'
    '<a href="mailto:public@example.org">Email me</a></main>', content_type='text/html')
serve(store, root/'cache', int(sys.argv[2]))
