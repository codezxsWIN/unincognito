"""Extract the focal person's published profile claims, not every mentioned author."""
import json
from urllib.parse import urljoin
from .model import canonical


def focal_person(value, base):
    nodes, pending = [], [(value, 0)]
    while pending and len(nodes) < 300:
        item, depth = pending.pop()
        if depth > 8:
            continue
        if isinstance(item, list):
            pending.extend((v, depth + 1) for v in item[:300])
        elif isinstance(item, dict):
            nodes.append(item)
            if '@graph' in item:
                pending.append((item['@graph'], depth + 1))
    def types(node):
        values = node.get('@type', [])
        return {x.rsplit('/', 1)[-1] for x in ([values] if isinstance(values, str) else values)
                if isinstance(x, str)} if isinstance(values, (list, str)) else set()
    index = {urljoin(base, n['@id']): n for n in nodes if isinstance(n.get('@id'), str)}
    def resolve(node):
        if isinstance(node, dict) and isinstance(node.get('@id'), str):
            return {**index.get(urljoin(base, node['@id']), {}), **node}
        return node
    def is_current(node):
        address = node.get('url') or node.get('@id')
        if not address:
            return True
        if not isinstance(address, str):
            return False
        try:
            return canonical(urljoin(base, address)) == canonical(base)
        except ValueError:
            return False
    pages = [n for n in nodes if 'ProfilePage' in types(n)]
    if pages:
        people = [resolve(n.get('mainEntity')) for n in pages if is_current(n)]
        people = [n for n in people if isinstance(n, dict) and 'Person' in types(n)]
    else:
        people = [n for n in nodes if 'Person' in types(n) and is_current(n)]
        if any(types(n) & {'Article', 'BlogPosting', 'NewsArticle', 'DiscussionForumPosting', 'Comment', 'Review', 'ItemList'} for n in nodes):
            return None
        if len(nodes) > 1:
            # A graph's publisher/author is not automatically the profile owner.
            people = [n for n in people if isinstance(n.get('url'), str) and is_current({'url': n['url']})]
    # Multiple unbound people make ownership attribution ambiguous.
    unique = {json.dumps(n, sort_keys=True): n for n in people}
    if len(unique) != 1:
        return None
    return next(iter(unique.values()))


def profile_fields(value, base):
    person = focal_person(value, base)
    if person is None:
        return {}

    def name(value):
        if isinstance(value, str):
            return value
        if isinstance(value, dict) and isinstance(value.get('name'), str):
            return value['name']
        return None

    address = person.get('address')
    location = address.get('addressLocality') if isinstance(address, dict) else None
    return dict(name=name(person.get('name')), bio=name(person.get('description')),
                company=name(person.get('worksFor')), location=location,
                blog=name(person.get('url')), college=name(person.get('alumniOf')))


def profile_claims(value, base):
    person = focal_person(value, base)
    if person is None:
        return [], [], []
    names = [person[k] for k in ('name', 'alternateName') if isinstance(person.get(k), str)]
    text = [person['description']] if isinstance(person.get('description'), str) else []
    links, seen = [], set()
    same_as = person.get('sameAs', [])
    for reference in ([same_as] if isinstance(same_as, (str, dict)) else same_as if isinstance(same_as, list) else [])[:100]:
        target = reference.get('@id') if isinstance(reference, dict) else reference
        if not isinstance(target, str):
            continue
        try:
            url = canonical(urljoin(base, target))
        except (ValueError, TypeError):
            continue
        if url in seen:
            continue
        seen.add(url)
        # Retain actual declared data; response hash binds it to the whole page.
        quote = json.dumps({k: person[k] for k in ('@type', '@id', 'name', 'sameAs') if k in person}, ensure_ascii=False)
        links.append((url, quote, True))
    return names, text, links
